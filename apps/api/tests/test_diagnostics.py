import os
import subprocess
import sys
from uuid import uuid4

import psycopg
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from pamoq.config import get_settings
from pamoq.guard import RateLimiter
from pamoq.legal import TERMS_VERSION

APP_DB = os.environ.get("TEST_APP_DATABASE_URL")


@pytest.mark.skipif(not APP_DB, reason="requires app and warehouse Postgres databases")
def test_diagnostics_are_server_only_and_expire(monkeypatch):
    for key, value in {
        "APP_DATABASE_URL": APP_DB, "WAREHOUSE_DATABASE_URL": os.environ["TEST_WAREHOUSE_URL"],
        "MASTER_KEY": Fernet.generate_key().decode(), "SYNC_RUNNER": "worker",
        "LEGACY_PASSWORD_AUTH": "true",
    }.items():
        monkeypatch.setenv(key, value)
    get_settings.cache_clear()
    from pamoq.main import app
    monkeypatch.setattr("pamoq.routes.auth.limiter", RateLimiter())

    def read_logs(*options):
        return subprocess.run([sys.executable, "-m", "pamoq.diagnostic_logs", *options],
                              check=True, text=True, capture_output=True).stdout

    with TestClient(app, base_url="http://localhost:3000") as browser:
        assert browser.get("/diagnostics").status_code == 404
        assert browser.post("/diagnostics/browser", json={"area": "build", "event": "browser_error"}).status_code == 401
        signed_up = browser.post("/auth/signup", json={
            "email": f"logs-{uuid4().hex}@example.com", "name": "Test owner", "country": "KE",
            "password": "mountains shelter a quiet river 52",
            "accept_terms": True, "terms_version": TERMS_VERSION,
        })
        assert signed_up.status_code == 201
        owner = browser.get("/auth/me").json()
        assert browser.get("/diagnostics").status_code == 404

        response = browser.post("/datasets?example=private-search", json={"name": "private-upload-name"})
        assert response.status_code == 422
        reference = response.headers["X-Pamoq-Reference"]
        data = read_logs("--category", "data", "--level", "warning", "--reference", reference)
        assert '"operation": "POST /datasets"' in data
        assert '"status_code": 422' in data
        assert "private" not in data
        assert read_logs("--workspace", str(uuid4()), "--reference", reference) == ""
        assert '"event": "session_started"' in read_logs("--workspace", owner["workspace_id"], "--category", "session")

        response = browser.post("/diagnostics/browser", json={
            "area": "build", "event": "browser_error", "message": "private exception text",
        })
        assert response.status_code == 204
        errors = read_logs("--workspace", owner["workspace_id"], "--category", "build", "--level", "error")
        assert '"event": "browser_error"' in errors
        assert "private exception text" not in errors

        with psycopg.connect(APP_DB) as conn:
            conn.execute("UPDATE workspace_logs SET created_at = now() - interval '31 days' WHERE reference = %s",
                         (reference,))
        assert read_logs("--reference", reference) == ""

    # Cleanup also runs at startup, regardless of which process runs syncs.
    with TestClient(app, base_url="http://localhost:3000") as browser:
        browser.get("/health")
        with psycopg.connect(APP_DB) as conn:
            assert conn.execute("SELECT count(*) FROM workspace_logs WHERE reference = %s",
                                (reference,)).fetchone() == (0,)
    get_settings.cache_clear()
