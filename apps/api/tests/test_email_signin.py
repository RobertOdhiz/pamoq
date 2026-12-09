import json
import os
from datetime import UTC, datetime
from uuid import uuid4

import pytest
import respx
from cryptography.fernet import Fernet
from fastapi import HTTPException
from fastapi.testclient import TestClient

from pamoq import email_signin
from pamoq.config import Settings, get_settings
from pamoq.legal import TERMS_VERSION
from pamoq.routes import models

APP_DB = os.environ.get("TEST_APP_DATABASE_URL")


@pytest.mark.anyio
async def test_brevo_message_uses_brand_theme_and_one_time_link():
    settings = Settings(_env_file=None, public_url="https://app.example.com",
                        brevo_api_key="test-sender-key", brevo_sender_email="signin@example.com")
    token = "x" * 43
    with respx.mock as router:
        send = router.post("https://api.brevo.com/v3/smtp/email").respond(201, json={"messageId": "test"})
        await email_signin.send_link(settings, "reader@example.com", token)
        request = send.calls.last.request
    assert request.headers["api-key"] == "test-sender-key"
    payload = json.loads(request.content)
    assert payload["sender"] == {"name": "pamoq", "email": "signin@example.com"}
    assert payload["to"][0]["email"] == "reader@example.com"
    for part in ("textContent", "htmlContent"):
        assert f"https://app.example.com/login/email#token={token}" in payload[part]
        assert "15 minutes" in payload[part]
        assert "https://app.example.com/terms" in payload[part]
        assert "https://app.example.com/privacy" in payload[part]
        assert f"© {datetime.now(UTC).year} pamoq. All rights reserved." in payload[part]
    assert payload["htmlContent"].count(f'href="https://app.example.com/login/email#token={token}"') == 2
    assert "paste it into your browser" in payload["htmlContent"]
    assert "prefers-color-scheme: dark" in payload["htmlContent"]


def test_incident_email_has_private_action_and_fallback_and_escapes_reference():
    from pamoq.email_signin import incident_email

    url = "https://app.example.com/issue/private-token"
    _, html = incident_email(url, 'ref-<unsafe>')
    assert html.count(f'href="{url}"') == 2
    assert "ref-&lt;unsafe&gt;" in html
    assert url in html


@pytest.mark.skipif(not APP_DB, reason="requires app and warehouse Postgres databases")
def test_passwordless_email_and_workspace_model_connections(monkeypatch):
    import asyncio

    import psycopg

    from pamoq import tenants
    from pamoq.security import hash_token

    warehouse = os.environ["TEST_WAREHOUSE_URL"]
    for name, value in {
        "APP_DATABASE_URL": APP_DB, "WAREHOUSE_DATABASE_URL": warehouse,
        "MASTER_KEY": Fernet.generate_key().decode(), "SYNC_RUNNER": "worker",
        "BREVO_API_KEY": "test-brevo", "BREVO_SENDER_EMAIL": "signin@example.com",
        "LEGACY_PASSWORD_AUTH": "false",
    }.items():
        monkeypatch.setenv(name, value)
    get_settings.cache_clear()
    email = f"link-{uuid4().hex[:12]}@example.com"
    token_list = []

    async def capture_delivery(_settings, recipient, token):
        assert recipient == email
        token_list.append(token)

    async def check_model(connection):
        if connection.key == "bad-key":
            raise HTTPException(422, "The API key was rejected.")

    monkeypatch.setattr(email_signin, "send_link", capture_delivery)
    monkeypatch.setattr(models, "verify", check_model)
    from pamoq.main import app

    consent = {"accept_terms": True, "terms_version": TERMS_VERSION}
    try:
        with TestClient(app, base_url="http://localhost:3000", headers={"Origin": "http://localhost:3000"}) as client:
            request = {"email": email, "next": "/app/settings#ai-providers"}
            assert client.post("/auth/email/start", json=request).status_code == 204
            first = token_list[-1]
            with psycopg.connect(APP_DB) as db:
                assert db.execute("SELECT token_hash FROM email_signin_links WHERE email = %s",
                                  (email,)).fetchone() == (hash_token(first),)
            assert client.post("/auth/email/redeem", json={"token": first}).json() == {"next": "/signup/email"}
            assert client.post("/auth/email/redeem", json={"token": first}).status_code == 410
            assert client.get("/auth/email/pending").json()["email"] == email
            assert client.post("/auth/email/complete", json={"name": "Alex", "country": "KE"}).status_code == 422
            assert client.post("/auth/email/complete", json={
                "name": "Alex", "country": "KE", **consent,
            }).status_code == 201
            assert client.get("/auth/me").json()["email"] == email
            account = client.get("/account").json()
            assert account["has_password"] is False
            initial_consent = account["consent"]
            assert client.post("/auth/login", json={"email": email, "password": "anything"}).status_code == 404
            assert client.post("/account/password", json={"new": "disabled"}).status_code == 404

            base = "/workspace/models"
            assert client.get(base).json() == {"primary": None, "connections": []}
            assert client.put(f"{base}/connections/groq", json={"api_key": "bad-key"}).status_code == 422
            assert client.get(base).json()["connections"] == []
            for provider in ("groq", "claude", "chatgpt", "openrouter", "gemini"):
                linked = client.put(f"{base}/connections/{provider}", json={"api_key": "verified-key"})
                assert linked.status_code == 200 and linked.json()["primary"] == "groq"
                assert "verified-key" not in linked.text
            with psycopg.connect(APP_DB) as db:
                rows = db.execute("SELECT key_enc FROM model_connections").fetchall()
                assert len(rows) == 5 and all(key != "verified-key" for (key,) in rows)
            assert client.put(f"{base}/primary", json={"provider": "claude"}).json()["primary"] == "claude"
            assert client.delete(f"{base}/connections/claude").json()["primary"] is None

            assert client.post("/auth/logout").status_code == 204
            assert client.post("/auth/email/start", json=request).status_code == 204
            second = token_list[-1]
            response = client.post("/auth/email/redeem", json={"token": second})
            assert response.json() == {"next": "/app/settings#ai-providers"}
            assert "HttpOnly" in response.headers["set-cookie"]
            assert client.get("/auth/me").json()["email"] == email
            assert client.get("/account").json()["consent"] == initial_consent

            assert client.post("/auth/email/start", json=request).status_code == 204
            with psycopg.connect(APP_DB) as db:
                db.execute("UPDATE email_signin_links SET expires_at = now() - interval '1 second' "
                           "WHERE email = %s", (email,))
            assert client.post("/auth/email/redeem", json={"token": token_list[-1]}).status_code == 410
    finally:
        async def drop(slug):
            async with await psycopg.AsyncConnection.connect(warehouse, autocommit=True) as conn:
                await tenants.drop_warehouse_space(conn, slug)

        with psycopg.connect(APP_DB) as db:
            row = db.execute("SELECT t.slug, t.id FROM users u JOIN tenants t ON t.id = u.tenant_id "
                             "WHERE u.email = %s", (email,)).fetchone()
            db.execute("DELETE FROM email_signin_links WHERE email = %s", (email,))
            if row:
                db.execute("DELETE FROM tenants WHERE id = %s", (row[1],))
        if row:
            asyncio.run(drop(row[0]))
        get_settings.cache_clear()
