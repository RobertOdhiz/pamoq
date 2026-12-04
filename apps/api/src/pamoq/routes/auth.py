"""Sign up, sign in, sign out. Session token lives in an httpOnly, SameSite=Lax cookie."""

import json
import logging
import re
import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

import httpx
import psycopg
from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field, field_validator

from pamoq import email_signin, google_signin, schedule, tenants
from pamoq.deps import SESSION_COOKIE, Services, current_user, services
from pamoq.guard import client_ip, limiter, password_problems
from pamoq.legal import PRIVACY_VERSION, TERMS_VERSION
from pamoq.security import hash_password, hash_token, new_session_token, verify_password

log = logging.getLogger(__name__)
router = APIRouter(prefix="/auth", tags=["auth"])

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MAX_FAILED_LOGINS = 5
LOCKOUT = timedelta(minutes=15)
# Verified against when the email doesn't exist, so response time doesn't reveal which emails exist
_DUMMY_HASH = hash_password("timing-equaliser-not-a-real-password")


def normalise_email(v: str) -> str:
    v = v.strip().lower()
    if not EMAIL_RE.match(v) or len(v) > 254:
        raise ValueError("Enter a valid email address")
    return v


class Credentials(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(min_length=1, max_length=200)

    @field_validator("email")
    @classmethod
    def valid_email(cls, v: str) -> str:
        return normalise_email(v)


class SignUp(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    email: str = Field(max_length=254)
    password: str = Field(min_length=1, max_length=200)
    workspace: str | None = Field(default=None, max_length=100)
    country: str = Field(pattern=r"^[A-Z]{2}$")
    accept_terms: Literal[True]  # must be explicitly true; anything else is a validation error
    terms_version: str = Field(max_length=40)
    timezone: str | None = Field(default=None, max_length=64)  # from the browser, not asked

    @field_validator("email")
    @classmethod
    def valid_email(cls, v: str) -> str:
        return normalise_email(v)

    @field_validator("name", "workspace")
    @classmethod
    def clean(cls, v):
        return " ".join(v.split()) if isinstance(v, str) else v


class PasswordCheck(BaseModel):
    password: str = Field(max_length=200)
    email: str = Field(default="", max_length=254)
    name: str = Field(default="", max_length=100)


def me_payload(user: dict) -> dict:
    return {"id": str(user["id"]), "email": user["email"], "name": user["name"],
            "workspace": user["tenant_name"]}


async def _create_session(conn, svc: Services, user_id) -> tuple[str, datetime]:
    raw, token_hash = new_session_token()
    expires = datetime.now(UTC) + timedelta(days=svc.settings.session_days)
    await conn.execute(
        "INSERT INTO sessions (token_hash, user_id, expires_at) VALUES (%s, %s, %s)",
        (token_hash, user_id, expires),
    )
    return raw, expires


def _session_cookie(svc: Services, response: Response, raw: str, expires: datetime) -> None:
    response.set_cookie(SESSION_COOKIE, raw, httponly=True, samesite="lax",
                        secure=svc.settings.cookie_secure, expires=expires, path="/")


async def start_session(svc: Services, response: Response, user_id) -> None:
    async with svc.app_db.connection() as conn:
        session = await _create_session(conn, svc, user_id)
    _session_cookie(svc, response, *session)


def require_current_terms(version: str) -> None:
    if version != TERMS_VERSION:
        raise HTTPException(409, "Our terms changed. Reload the page and review them.")


async def _record_terms(conn, user_id) -> None:
    await conn.execute(
        """UPDATE users SET terms_version = %s, terms_accepted_at = now(), privacy_version = %s
           WHERE id = %s AND (terms_version IS DISTINCT FROM %s OR privacy_version IS DISTINCT FROM %s)""",
        (TERMS_VERSION, PRIVACY_VERSION, user_id, TERMS_VERSION, PRIVACY_VERSION),
    )


@router.post("/password-check")
async def password_check(body: PasswordCheck, request: Request) -> dict:
    """Live feedback for the sign-up form, using exactly the rules sign-up enforces."""
    limiter.check(f"pwcheck:{client_ip(request)}", 60, 60)
    return {"problems": password_problems(body.password, body.email, body.name)}


@router.post("/signup", status_code=201)
async def signup(body: SignUp, request: Request, response: Response,
                 svc: Annotated[Services, Depends(services)]) -> dict:
    if not svc.settings.legacy_password_auth:
        raise HTTPException(404, "Continue with Google or email.")
    limiter.check(f"signup:{client_ip(request)}", 5, 600)
    if body.terms_version != TERMS_VERSION:
        raise HTTPException(409, "Our terms changed while you were signing up. Please reload the "
                                 "page and review them.")
    if problems := password_problems(body.password, body.email, body.name):
        raise HTTPException(422, problems[0])
    user_id, workspace = await create_account(svc, body.email, body.name, hash_password(body.password),
                                              body.country, body.workspace, body.timezone)
    await start_session(svc, response, user_id)
    return {"id": str(user_id), "email": body.email, "name": body.name, "workspace": workspace}


async def create_account(svc: Services, email: str, name: str, password_hash: str, country: str,
                         workspace: str | None, timezone: str | None, google_sub: str | None = None):
    """A new workspace with its first user. Returns (user id, workspace name)."""
    async with svc.app_db.connection() as app, svc.warehouse.connection() as wh:
        cur = await app.execute("SELECT 1 FROM users WHERE email = %s", (email,))
        if await cur.fetchone():
            raise HTTPException(409, "An account with this email already exists. Try signing in.")
        workspace = (workspace or "").strip() or f"{name}'s workspace"
        tenant = await tenants.create_tenant(app, wh, svc.vault, workspace, svc.settings)
        try:  # schedule times like 08:00 should mean the user's 08:00 from day one
            tz = schedule.valid_timezone(timezone) if timezone else "UTC"
        except ValueError:
            tz = "UTC"
        await app.execute("UPDATE tenants SET timezone = %s WHERE id = %s", (tz, tenant["id"]))
        user_id = uuid.uuid4()
        now = datetime.now(UTC)
        try:
            await app.execute(
                "INSERT INTO users (id, tenant_id, email, name, password_hash, country, "
                "terms_version, terms_accepted_at, privacy_version, google_sub) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (user_id, tenant["id"], email, name, password_hash,
                 country, TERMS_VERSION, now, PRIVACY_VERSION, google_sub),
            )
        except psycopg.errors.UniqueViolation:
            await app.execute("DELETE FROM tenants WHERE id = %s", (tenant["id"],))
            await tenants.drop_warehouse_space(wh, tenant["slug"])
            raise HTTPException(409, "An account with this email already exists.") from None
    log.info("signup: new workspace %s (country %s%s)", tenant["slug"], country, ", Google" if google_sub else "")
    return user_id, workspace


@router.post("/login")
async def login(body: Credentials, request: Request, response: Response,
                svc: Annotated[Services, Depends(services)]) -> dict:
    if not svc.settings.legacy_password_auth:
        raise HTTPException(404, "Continue with Google or email.")
    limiter.check(f"login:{client_ip(request)}", 10, 60)
    async with svc.app_db.connection() as conn:
        cur = await conn.execute(
            "SELECT u.*, t.name AS tenant_name FROM users u JOIN tenants t ON t.id = u.tenant_id "
            "WHERE u.email = %s", (body.email,))
        user = await cur.fetchone()
        if user and user["locked_until"] and user["locked_until"] > datetime.now(UTC):
            raise HTTPException(429, "Too many failed attempts. Try again in 15 minutes.")
        ok = verify_password(user["password_hash"] if user else _DUMMY_HASH, body.password)
        if not user or not ok:
            if user:
                await conn.execute(
                    "UPDATE users SET failed_logins = failed_logins + 1, locked_until = CASE "
                    "WHEN failed_logins + 1 >= %s THEN now() + %s ELSE NULL END WHERE id = %s",
                    (MAX_FAILED_LOGINS, LOCKOUT, user["id"]))
            raise HTTPException(401, "Email or password is incorrect.")
        await conn.execute("UPDATE users SET failed_logins = 0, locked_until = NULL WHERE id = %s",
                           (user["id"],))
    await start_session(svc, response, user["id"])
    return me_payload(user)


@router.post("/logout", status_code=204)
async def logout(response: Response, svc: Annotated[Services, Depends(services)],
                 pamoq_session: str | None = Cookie(default=None)) -> None:
    """Ends this browser's session only."""
    if pamoq_session:
        async with svc.app_db.connection() as conn:
            await conn.execute("DELETE FROM sessions WHERE token_hash = %s",
                               (hash_token(pamoq_session),))
    response.delete_cookie(SESSION_COOKIE, path="/")


@router.post("/logout-everywhere", status_code=204)
async def logout_everywhere(response: Response, svc: Annotated[Services, Depends(services)],
                            user: Annotated[dict, Depends(current_user)]) -> None:
    async with svc.app_db.connection() as conn:
        await conn.execute("DELETE FROM sessions WHERE user_id = %s", (user["id"],))
    response.delete_cookie(SESSION_COOKIE, path="/")


@router.get("/me")
async def me(user: Annotated[dict, Depends(current_user)],
             svc: Annotated[Services, Depends(services)]) -> dict:
    async with svc.app_db.connection() as conn:
        rows = await (await conn.execute(
            """SELECT t.id, t.name, t.id = %s AS owned FROM tenants t
               WHERE t.id = %s OR EXISTS (
                 SELECT 1 FROM workspace_members m WHERE m.tenant_id = t.id AND m.user_id = %s
               )
               ORDER BY owned DESC, lower(t.name), t.id""",
            (user["home_tenant_id"], user["home_tenant_id"], user["id"]),
        )).fetchall()
        pending = await (await conn.execute(
            "SELECT count(*) AS count FROM workspace_invitations WHERE email = %s AND expires_at > now()",
            (user["email"],),
        )).fetchone()
    return {**me_payload(user), "workspace_id": str(user["tenant_id"]),
            "workspace_role": "owner" if user["tenant_id"] == user["home_tenant_id"] else "member",
            "workspaces": [{"id": str(row["id"]), "name": row["name"],
                            "role": "owner" if row["owned"] else "member"} for row in rows],
            "pending_invitations": pending["count"]}


# --- Sign in with Google ----------------------------------------------------------------------------

def _google_on(svc: Services) -> bool:
    return bool(svc.settings.google_oauth_client_id and svc.settings.google_oauth_client_secret.get_secret_value())


def _set_cookie(svc: Services, response: Response, name: str, data: dict, seconds: int) -> None:
    response.set_cookie(name, svc.vault.encrypt(json.dumps(data)), max_age=seconds, httponly=True,
                        samesite="lax", secure=svc.settings.cookie_secure, path="/")


@router.get("/google/config")
async def google_config(svc: Annotated[Services, Depends(services)]) -> dict:
    return {"enabled": _google_on(svc)}


@router.get("/google/start")
async def google_start(request: Request, svc: Annotated[Services, Depends(services)],
                       next: str = "/app", accept_terms: bool = False, terms_version: str = ""):
    if not _google_on(svc):
        raise HTTPException(404, "Sign in with Google isn't set up on this server.")
    if not accept_terms:
        raise HTTPException(422, "Accept the Terms of use to continue.")
    require_current_terms(terms_version)
    limiter.check(f"google:{client_ip(request)}", 20, 600)
    url, flow = google_signin.start(svc.settings.google_oauth_client_id, svc.settings.public_url, next)
    flow["terms_version"] = terms_version
    response = RedirectResponse(url, status_code=302)
    _set_cookie(svc, response, google_signin.FLOW_COOKIE, flow, google_signin.FLOW_SECONDS)
    return response


@router.get("/google/callback")
async def google_callback(request: Request, svc: Annotated[Services, Depends(services)],
                          code: str = "", state: str = "", error: str = ""):
    """Google sends the browser back here. Every outcome redirects to a page in the web app."""
    base = svc.settings.public_url.rstrip("/")
    flow = google_signin.read_cookie(request.cookies.get(google_signin.FLOW_COOKIE), svc.vault.decrypt)

    def back(path: str) -> RedirectResponse:
        r = RedirectResponse(base + path, status_code=302)
        r.delete_cookie(google_signin.FLOW_COOKIE, path="/")
        return r

    if error or not code:
        return back("/login?error=google_cancelled")
    if not flow or flow.get("terms_version") != TERMS_VERSION:
        return back("/login?error=google_expired")
    limiter.check(f"google:{client_ip(request)}", 20, 600)
    try:
        who = await google_signin.finish(code, state, flow, svc.settings.google_oauth_client_id,
                                         svc.settings.google_oauth_client_secret.get_secret_value(),
                                         svc.settings.public_url)
    except google_signin.SignInError as e:
        return back(f"/login?error=google_{e.code}")
    async with svc.app_db.connection() as conn:
        user = await (await conn.execute("SELECT * FROM users WHERE email = %s", (who.email,))).fetchone()
        if user and user["google_sub"] and user["google_sub"] != who.sub:
            return back("/login?error=google_mismatch")
        if user and not user["google_sub"]:     # link a verified Google email on first use
            await conn.execute("UPDATE users SET google_sub = %s WHERE id = %s", (who.sub, user["id"]))
        if user:
            await _record_terms(conn, user["id"])
    if user:
        r = back(flow["next"])
        await start_session(svc, r, user["id"])
        return r
    r = back("/signup/google")
    _set_cookie(svc, r, google_signin.PENDING_COOKIE,
                {"sub": who.sub, "email": who.email, "name": who.name, "next": flow["next"],
                 "exp": int(datetime.now(UTC).timestamp()) + google_signin.PENDING_SECONDS},
                google_signin.PENDING_SECONDS)
    return r


@router.get("/google/pending")
async def google_pending(request: Request, svc: Annotated[Services, Depends(services)]) -> dict:
    """Who is finishing sign-up with Google (for the last step's form)."""
    pending = google_signin.read_cookie(request.cookies.get(google_signin.PENDING_COOKIE), svc.vault.decrypt)
    if not pending:
        raise HTTPException(404, "That sign-in has expired. Start again with Continue with Google.")
    return {"email": pending["email"], "name": pending["name"]}


class GoogleSignUp(BaseModel):
    workspace: str | None = Field(default=None, max_length=100)
    country: str = Field(pattern=r"^[A-Z]{2}$")
    accept_terms: Literal[True]
    terms_version: str = Field(max_length=40)
    timezone: str | None = Field(default=None, max_length=64)


@router.post("/google/complete", status_code=201)
async def google_complete(body: GoogleSignUp, request: Request, response: Response,
                          svc: Annotated[Services, Depends(services)]) -> dict:
    limiter.check(f"signup:{client_ip(request)}", 5, 600)
    pending = google_signin.read_cookie(request.cookies.get(google_signin.PENDING_COOKIE), svc.vault.decrypt)
    if not pending:
        raise HTTPException(410, "That sign-in has expired. Start again with Continue with Google.")
    if body.terms_version != TERMS_VERSION:
        raise HTTPException(409, "Our terms changed while you were signing up. Please reload the page and review them.")
    user_id, workspace = await create_account(svc, pending["email"], pending["name"], google_signin.NO_PASSWORD,
                                              body.country, body.workspace, body.timezone, pending["sub"])
    await start_session(svc, response, user_id)
    response.delete_cookie(google_signin.PENDING_COOKIE, path="/")
    return {"id": str(user_id), "email": pending["email"], "name": pending["name"], "workspace": workspace,
            "next": google_signin.safe_next(pending.get("next"))}


# --- Continue with email -------------------------------------------------------------------------

class EmailStart(BaseModel):
    email: str = Field(max_length=254)
    next: str = Field(default="/app", max_length=300)
    accept_terms: Literal[True]
    terms_version: str = Field(max_length=40)

    @field_validator("email")
    @classmethod
    def valid_email(cls, value: str) -> str:
        return normalise_email(value)


class EmailToken(BaseModel):
    token: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$")


class EmailSignUp(GoogleSignUp):
    name: str = Field(min_length=1, max_length=100)

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        if not (name := " ".join(value.split())):
            raise ValueError("Enter your name")
        return name


@router.post("/email/start", status_code=204)
async def email_start(body: EmailStart, request: Request,
                      svc: Annotated[Services, Depends(services)]) -> None:
    if not email_signin.enabled(svc.settings):
        raise HTTPException(503, "Email sign-in is temporarily unavailable.")
    require_current_terms(body.terms_version)
    limiter.check(f"email-link-ip:{client_ip(request)}", 10, 900)
    limiter.check(f"email-link-recipient:{hash_token(body.email)}", 3, 900)
    raw, token_hash = new_session_token()
    expires = datetime.now(UTC) + timedelta(minutes=email_signin.LINK_MINUTES)
    async with svc.app_db.connection() as conn:
        await conn.execute("DELETE FROM email_signin_links WHERE expires_at <= now()")
        await conn.execute(
            """INSERT INTO email_signin_links (token_hash, email, return_path, terms_version, expires_at)
               VALUES (%s, %s, %s, %s, %s)""",
            (token_hash, body.email, google_signin.safe_next(body.next), body.terms_version, expires),
        )
    try:
        await email_signin.send_link(svc.settings, body.email, raw)
    except httpx.HTTPError:
        log.warning("Brevo could not send a sign-in email")
        raise HTTPException(503, "Could not send a sign-in link. Try again shortly.") from None


@router.post("/email/redeem")
async def email_redeem(body: EmailToken, request: Request, response: Response,
                       svc: Annotated[Services, Depends(services)]) -> dict:
    limiter.check(f"email-redeem:{client_ip(request)}", 30, 900)
    async with svc.app_db.connection() as conn, conn.transaction():
        link = await (await conn.execute(
            """DELETE FROM email_signin_links WHERE token_hash = %s AND expires_at > now()
               RETURNING email, return_path, terms_version""",
            (hash_token(body.token),),
        )).fetchone()
        if not link:
            raise HTTPException(410, "This link has expired or already been used. Request a new link.")
        require_current_terms(link["terms_version"])
        user = await (await conn.execute(
            "SELECT id FROM users WHERE email = %s FOR UPDATE", (link["email"],)
        )).fetchone()
        session = None
        if user:
            await _record_terms(conn, user["id"])
            session = await _create_session(conn, svc, user["id"])

    if session:
        _session_cookie(svc, response, *session)
        return {"next": link["return_path"]}

    expires = int(datetime.now(UTC).timestamp()) + google_signin.PENDING_SECONDS
    _set_cookie(svc, response, email_signin.PENDING_COOKIE,
                {"email": link["email"], "next": link["return_path"], "exp": expires}, google_signin.PENDING_SECONDS)
    return {"next": "/signup/email"}


def _email_pending(request: Request, svc: Services) -> dict:
    pending = google_signin.read_cookie(request.cookies.get(email_signin.PENDING_COOKIE), svc.vault.decrypt)
    if not pending:
        raise HTTPException(410, "Your email verification has expired. Request a new link.")
    return pending


@router.get("/email/pending")
async def email_pending(request: Request, svc: Annotated[Services, Depends(services)]) -> dict:
    return {"email": _email_pending(request, svc)["email"], "name": ""}


@router.post("/email/complete", status_code=201)
async def email_complete(body: EmailSignUp, request: Request, response: Response,
                         svc: Annotated[Services, Depends(services)]) -> dict:
    limiter.check(f"signup:{client_ip(request)}", 5, 600)
    pending = _email_pending(request, svc)
    require_current_terms(body.terms_version)
    email = pending["email"]
    user_id, workspace = await create_account(svc, email, body.name, google_signin.NO_PASSWORD,
                                              body.country, body.workspace, body.timezone)
    await start_session(svc, response, user_id)
    response.delete_cookie(email_signin.PENDING_COOKIE, path="/")
    return {"id": str(user_id), "email": email, "name": body.name, "workspace": workspace,
            "next": google_signin.safe_next(pending.get("next"))}
