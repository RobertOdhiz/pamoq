import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError

from pamoq.guard import RateLimiter, SecurityMiddleware, password_problems
from pamoq.routes.auth import SignUp


@pytest.mark.parametrize("pw,email,name,expect", [
    ("short", "", "", "at least 12"),
    ("passwordpassword", "", "", "too common"),
    ("111111111111111", "", "", "too common"),
    ("amina.wanjiku-2026!", "amina.wanjiku@x.co", "", "email"),
    ("OdhiamboRocks2026", "", "Robert Odhiambo", "name"),
])
def test_password_problems(pw, email, name, expect):
    assert any(expect in p for p in password_problems(pw, email, name))


def test_good_passphrase_accepted():
    assert password_problems("mangoes ripen in march", "amina@x.co", "Amina Wanjiku") == []


def test_rate_limiter_blocks_after_limit():
    rl = RateLimiter()
    for _ in range(3):
        rl.check("k", 3, 60)
    with pytest.raises(HTTPException) as e:
        rl.check("k", 3, 60)
    assert e.value.status_code == 429 and int(e.value.headers["Retry-After"]) > 0
    rl.check("other", 3, 60)  # other keys unaffected


def test_cross_site_writes_blocked_and_headers_set():
    app = FastAPI()
    app.add_middleware(SecurityMiddleware, allowed_origins=["http://localhost:3000"])

    @app.post("/x")
    def x():
        return {"ok": True}

    c = TestClient(app)
    assert c.post("/x", headers={"Origin": "https://evil.example"}).status_code == 403
    assert c.post("/x", headers={"Referer": "https://evil.example/page"}).status_code == 403
    ok = c.post("/x", headers={"Origin": "http://localhost:3000"})
    assert ok.status_code == 200
    assert ok.headers["X-Content-Type-Options"] == "nosniff" and ok.headers["Cache-Control"] == "no-store"
    assert c.post("/x").status_code == 200  # non-browser clients without Origin


BASE = {"name": "Amina", "email": "Amina@Example.com ", "password": "mangoes ripen in march",
        "country": "KE", "terms_version": "2026-11-14"}


def test_signup_requires_explicit_terms_acceptance():
    assert SignUp(**BASE, accept_terms=True).email == "amina@example.com"
    for bad in (False, None, "yes"):
        with pytest.raises(ValidationError):
            SignUp(**BASE, accept_terms=bad)
    with pytest.raises(ValidationError):
        SignUp(**{k: v for k, v in BASE.items()}, accept_terms=True) if False else SignUp(
            **{**BASE, "country": "Kenya"}, accept_terms=True)
