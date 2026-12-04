"""Sign in with Google (OpenID Connect, authorization code flow with PKCE).

Off unless GOOGLE_OAUTH_CLIENT_ID and GOOGLE_OAUTH_CLIENT_SECRET are set. The browser is sent to
Google with a random state, nonce and PKCE challenge, kept in a short-lived encrypted cookie. On the
way back pamoq exchanges the code for an ID token directly with Google and checks it fully: signature
against Google's published keys, issuer, audience (our client id), expiry, nonce, and that Google has
verified the email address. Only then does it trust the email.

- An existing account with that email signs in, and is linked to that Google account (by its
  stable subject id). An account already linked to a different Google account is refused.
- Someone new finishes sign-up in pamoq (country, workspace, terms): the verified identity waits in
  a second encrypted cookie for 15 minutes. Their account has no password.
"""

import base64
import hashlib
import json
import re
import secrets
import time
from dataclasses import dataclass
from urllib.parse import urlencode

import httpx
import jwt

AUTHORIZE = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN = "https://oauth2.googleapis.com/token"
JWKS = "https://www.googleapis.com/oauth2/v3/certs"
ISSUERS = ("https://accounts.google.com", "accounts.google.com")
FLOW_COOKIE = "pamoq_google_flow"
PENDING_COOKIE = "pamoq_google_signup"
FLOW_SECONDS = 600
PENDING_SECONDS = 900
NO_PASSWORD = "!google"      # Stored sentinel for accounts created without a password.

_keys: dict = {"at": 0.0, "keys": {}}


class SignInError(Exception):
    """`code` goes back to the sign-in page, which explains it."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


@dataclass
class Identity:
    sub: str
    email: str
    name: str


def redirect_uri(public_url: str) -> str:
    return public_url.rstrip("/") + "/api/v1/auth/google/callback"


def safe_next(raw: str | None) -> str:
    """Only back into the workspace: anything else could be an open-redirect trick."""
    if raw and len(raw) < 300 and "//" not in raw and re.fullmatch(r"/app(/[\w/-]*)?(#[\w-]*)?", raw):
        return raw
    return "/app"


def start(client_id: str, public_url: str, next_path: str) -> tuple[str, dict]:
    """(Google's sign-in address, the flow values to keep in the encrypted cookie)."""
    verifier = secrets.token_urlsafe(48)
    flow = {"state": secrets.token_urlsafe(24), "nonce": secrets.token_urlsafe(24), "verifier": verifier,
            "next": safe_next(next_path), "exp": int(time.time()) + FLOW_SECONDS}
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    url = AUTHORIZE + "?" + urlencode({
        "client_id": client_id, "redirect_uri": redirect_uri(public_url), "response_type": "code",
        "scope": "openid email profile", "state": flow["state"], "nonce": flow["nonce"],
        "code_challenge": challenge, "code_challenge_method": "S256", "prompt": "select_account",
    })
    return url, flow


def read_cookie(raw: str | None, decrypt) -> dict | None:
    if not raw:
        return None
    try:
        data = json.loads(decrypt(raw))
    except (ValueError, TypeError):
        return None
    return data if data.get("exp", 0) > time.time() else None


async def _signing_key(kid: str, transport: httpx.AsyncBaseTransport | None = None):
    if kid not in _keys["keys"] or time.time() - _keys["at"] > 3600:
        async with httpx.AsyncClient(timeout=10, transport=transport) as http:
            r = await http.get(JWKS)
            r.raise_for_status()
        _keys["keys"] = {k["kid"]: jwt.PyJWK(k) for k in r.json().get("keys", [])}
        _keys["at"] = time.time()
    if kid not in _keys["keys"]:
        raise SignInError("failed")
    return _keys["keys"][kid].key


async def finish(code: str, state: str, flow: dict | None, client_id: str, client_secret: str, public_url: str,
                 transport: httpx.AsyncBaseTransport | None = None) -> Identity:
    """Checks the state, exchanges the code with Google and verifies the ID token."""
    if not flow or not secrets.compare_digest(flow.get("state", ""), state or ""):
        raise SignInError("expired")
    try:
        async with httpx.AsyncClient(timeout=15, transport=transport) as http:
            r = await http.post(TOKEN, data={
                "code": code, "client_id": client_id, "client_secret": client_secret,
                "redirect_uri": redirect_uri(public_url), "grant_type": "authorization_code",
                "code_verifier": flow["verifier"]})
            r.raise_for_status()
        token = r.json()["id_token"]
        header = jwt.get_unverified_header(token)
        key = await _signing_key(header.get("kid", ""), transport)
        claims = jwt.decode(token, key, algorithms=["RS256"], audience=client_id, issuer=ISSUERS,
                            options={"require": ["exp", "iat", "sub", "aud", "iss"]})
    except SignInError:
        raise
    except (httpx.HTTPError, KeyError, ValueError, jwt.PyJWTError):
        raise SignInError("failed") from None
    if not secrets.compare_digest(str(claims.get("nonce", "")), flow["nonce"]):
        raise SignInError("failed")
    if not claims.get("email") or claims.get("email_verified") is not True:
        raise SignInError("unverified")
    email = str(claims["email"]).strip().lower()
    return Identity(sub=str(claims["sub"]), email=email, name=str(claims.get("name") or email.split("@")[0])[:100])
