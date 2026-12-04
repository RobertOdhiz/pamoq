import asyncio
import json
import os
import time
import uuid
from urllib.parse import parse_qs, urlparse

import jwt
import pytest
import respx
from cryptography.hazmat.primitives.asymmetric import rsa

from pamoq import google_signin
from pamoq.google_signin import SignInError
from pamoq.legal import TERMS_VERSION

CLIENT = "123-abc.apps.googleusercontent.com"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
JWK = {**json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(KEY.public_key())), "kid": "k1", "alg": "RS256", "use": "sig"}


def id_token(**over) -> str:
    now = int(time.time())
    claims = {"iss": "https://accounts.google.com", "aud": CLIENT, "sub": "1089", "email": "Amina@Example.com",
              "email_verified": True, "name": "Amina W", "iat": now, "exp": now + 600, "nonce": "n1", **over}
    return jwt.encode(claims, KEY, algorithm="RS256", headers={"kid": "k1"})


FLOW = {"state": "s1", "nonce": "n1", "verifier": "v" * 50, "next": "/app", "exp": time.time() + 600}


def run(token: str, state: str = "s1", flow: dict | None = FLOW):
    google_signin._keys.update(at=0.0, keys={})
    with respx.mock:
        respx.get(google_signin.JWKS).respond(json={"keys": [JWK]})
        tok = respx.post(google_signin.TOKEN).respond(json={"id_token": token})
        who = asyncio.run(google_signin.finish("code1", state, flow, CLIENT, "secret", "https://pamoq.example.com"))
        form = parse_qs(tok.calls.last.request.content.decode())
    return who, form


def test_start_uses_pkce_state_and_nonce():
    url, flow = google_signin.start(CLIENT, "https://pamoq.example.com/", "/app/datasets/1")
    q = {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}
    assert q["redirect_uri"] == "https://pamoq.example.com/api/v1/auth/google/callback"
    assert q["state"] == flow["state"] and q["nonce"] == flow["nonce"] and q["code_challenge_method"] == "S256"
    assert q["scope"] == "openid email profile" and flow["next"] == "/app/datasets/1"


@pytest.mark.parametrize("raw,expected", [("/app/x", "/app/x"), ("https://evil.example", "/app"),
                                          ("//evil.example/app", "/app"), ("/app\\..", "/app"), (None, "/app")])
def test_next_stays_inside_the_workspace(raw, expected):
    assert google_signin.safe_next(raw) == expected


def test_valid_token_gives_the_verified_email():
    who, form = run(id_token())
    assert (who.sub, who.email, who.name) == ("1089", "amina@example.com", "Amina W")
    assert form["code_verifier"] == ["v" * 50] and form["redirect_uri"] == ["https://pamoq.example.com/api/v1/auth/google/callback"]


@pytest.mark.parametrize("token,state,code", [
    (id_token(), "other", "expired"),                                   # state doesn't match the cookie
    (id_token(nonce="replayed"), "s1", "failed"),
    (id_token(aud="someone-else"), "s1", "failed"),                     # a token meant for another app
    (id_token(iss="https://evil.example"), "s1", "failed"),
    (id_token(exp=int(time.time()) - 10), "s1", "failed"),
    (id_token(email_verified=False), "s1", "unverified"),
])
def test_bad_tokens_are_refused(token, state, code):
    with pytest.raises(SignInError) as e:
        run(token, state)
    assert e.value.code == code


def test_token_signed_by_another_key_is_refused():
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    forged = jwt.encode({"iss": "https://accounts.google.com", "aud": CLIENT, "sub": "1", "email": "a@b.c",
                         "email_verified": True, "iat": int(time.time()), "exp": int(time.time()) + 60, "nonce": "n1"},
                        other, algorithm="RS256", headers={"kid": "k1"})
    with pytest.raises(SignInError):
        run(forged)


def test_missing_or_expired_flow_cookie_is_refused():
    with pytest.raises(SignInError, match="expired"):
        run(id_token(), flow=None)
    assert google_signin.read_cookie("garbage", lambda s: s) is None
    assert google_signin.read_cookie(json.dumps({"exp": time.time() - 1}), lambda s: s) is None


# --- the whole flow through the app (needs the dev databases) ---------------------------------------

APP_DB = os.environ.get("TEST_APP_DATABASE_URL")


@pytest.mark.skipif(not APP_DB, reason="set TEST_APP_DATABASE_URL and TEST_WAREHOUSE_URL to run against dev Postgres")
def test_google_sign_in_links_or_creates_accounts(monkeypatch):
    from cryptography.fernet import Fernet
    from fastapi.testclient import TestClient

    from pamoq.config import get_settings
    monkeypatch.setenv("APP_DATABASE_URL", APP_DB)
    monkeypatch.setenv("WAREHOUSE_DATABASE_URL", os.environ["TEST_WAREHOUSE_URL"])
    monkeypatch.setenv("MASTER_KEY", os.environ.get("TEST_MASTER_KEY") or Fernet.generate_key().decode())
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_ID", CLIENT)
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_SECRET", "secret")
    monkeypatch.setenv("LEGACY_PASSWORD_AUTH", "true")
    monkeypatch.setenv("SYNC_RUNNER", "worker")          # no background syncs in a test
    get_settings.cache_clear()
    email = f"g{uuid.uuid4().hex[:8]}@example.com"
    who = google_signin.Identity(sub=f"sub-{uuid.uuid4().hex[:8]}", email=email, name="Grace N")

    async def fake_finish(code, state, flow, *a, **k):
        if not flow or flow["state"] != state:
            raise SignInError("expired")
        return who
    monkeypatch.setattr(google_signin, "finish", fake_finish)

    from pamoq.main import app
    try:
        with TestClient(app, base_url="http://localhost:3000", headers={"Origin": "http://localhost:3000"}) as c:
            assert c.get("/auth/google/config").json() == {"enabled": True}
            start = c.get("/auth/google/start", params={"next": "/app/datasets"},
                          follow_redirects=False)
            assert start.status_code == 302 and start.headers["location"].startswith(google_signin.AUTHORIZE)
            state = parse_qs(urlparse(start.headers["location"]).query)["state"][0]

            # Someone new: finishes sign-up in pamoq, then has a session and no password
            r = c.get(f"/auth/google/callback?code=c&state={state}", follow_redirects=False)
            assert r.headers["location"].endswith("/signup/google")
            assert c.get("/auth/google/pending").json() == {"email": email, "name": "Grace N"}
            assert c.post("/auth/google/complete", json={"country": "KE"}).status_code == 422
            done = c.post("/auth/google/complete", json={"country": "KE", "accept_terms": True,
                                                         "terms_version": TERMS_VERSION, "timezone": "Africa/Nairobi"})
            assert done.status_code == 201 and c.get("/auth/me").json()["email"] == email
            assert c.post("/auth/login", json={"email": email, "password": "!google"}).status_code == 401
            account = c.get("/account").json()
            assert account["has_password"] is False
            initial_consent = account["consent"]
            # A Google account can add a password (no current one to give), then sign in with either
            assert c.post("/account/password", json={"new": "mangoes ripen in march 9"}).status_code == 204
            assert c.get("/account").json()["has_password"] is True
            assert c.post("/account/password", json={"new": "another long phrase 22"}).status_code == 400

            c.post("/auth/logout")
            assert c.post("/auth/login", json={"email": email, "password": "mangoes ripen in march 9"}).status_code == 200
            # Signing in again links straight to the same account
            c.post("/auth/logout")
            start = c.get("/auth/google/start", follow_redirects=False)
            state = parse_qs(urlparse(start.headers["location"]).query)["state"][0]
            r = c.get(f"/auth/google/callback?code=c&state={state}", follow_redirects=False)
            assert r.headers["location"].endswith("/app") and c.get("/auth/me").json()["email"] == email
            assert c.get("/account").json()["consent"] == initial_consent

            # A different Google account claiming the same email is refused
            who.sub = "someone-else"
            start = c.get("/auth/google/start", follow_redirects=False)
            state = parse_qs(urlparse(start.headers["location"]).query)["state"][0]
            r = c.get(f"/auth/google/callback?code=c&state={state}", follow_redirects=False)
            assert r.headers["location"].endswith("/login?error=google_mismatch")

            # A forged callback without the flow cookie goes nowhere
            c.cookies.clear()
            r = c.get("/auth/google/callback?code=c&state=whatever", follow_redirects=False)
            assert r.headers["location"].endswith("/login?error=google_expired")
    finally:
        import psycopg
        with psycopg.connect(APP_DB) as conn:
            row = conn.execute("SELECT t.slug, t.id FROM users u JOIN tenants t ON t.id = u.tenant_id WHERE u.email = %s",
                               (email,)).fetchone()
        if row:
            from pamoq import tenants
            asyncio.run(_drop(os.environ["TEST_WAREHOUSE_URL"], row[0], tenants))
            with psycopg.connect(APP_DB) as conn:
                conn.execute("DELETE FROM tenants WHERE id = %s", (row[1],))
        get_settings.cache_clear()


async def _drop(dsn, slug, tenants):
    import psycopg
    async with await psycopg.AsyncConnection.connect(dsn, autocommit=True) as conn:
        await tenants.drop_warehouse_space(conn, slug)

