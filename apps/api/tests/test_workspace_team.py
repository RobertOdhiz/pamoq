import os
from uuid import uuid4

import psycopg
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from pamoq import email_signin
from pamoq.config import get_settings
from pamoq.legal import TERMS_VERSION

APP_DB = os.environ.get("TEST_APP_DATABASE_URL")


@pytest.mark.skipif(not APP_DB, reason="requires app and warehouse Postgres databases")
def test_workspaces_invite_switch_isolate_and_revoke(monkeypatch):
    for name, value in {
        "APP_DATABASE_URL": APP_DB, "WAREHOUSE_DATABASE_URL": os.environ["TEST_WAREHOUSE_URL"],
        "MASTER_KEY": Fernet.generate_key().decode(), "SYNC_RUNNER": "worker",
        "BREVO_API_KEY": "test-key", "BREVO_SENDER_EMAIL": "signin@example.com",
        "LEGACY_PASSWORD_AUTH": "true",
    }.items():
        monkeypatch.setenv(name, value)
    get_settings.cache_clear()
    deliveries = []
    email_bodies = []

    async def deliver(_settings, recipient, subject, text, html=None):
        deliveries.append((recipient, subject))
        email_bodies.append((text, html))

    monkeypatch.setattr(email_signin, "send_message", deliver)
    from pamoq.main import app

    suffix = uuid4().hex[:10]
    owner_email, member_email, stranger_email = [f"{name}-{suffix}@example.com" for name in ("owner", "member", "stranger")]
    try:
        with TestClient(app, base_url="http://localhost:3000") as browser:
            class Session:
                def __init__(self):
                    self.cookies = type(browser.cookies)()

                def request(self, method, path, **kwargs):
                    browser.cookies = self.cookies
                    response = browser.request(method, path, **kwargs)
                    self.cookies = type(browser.cookies)(browser.cookies)
                    return response

                def __getattr__(self, method):
                    return lambda path, **kwargs: self.request(method.upper(), path, **kwargs)

            owner, member, stranger = Session(), Session(), Session()

            def signup(client, email, workspace):
                response = client.post("/auth/signup", json={
                    "email": email, "name": "Amina", "workspace": workspace, "country": "KE",
                    "password": "mountains shelter a quiet river 52",
                    "accept_terms": True, "terms_version": TERMS_VERSION,
                })
                assert response.status_code == 201, response.text
                return client.get("/auth/me").json()

            owner_account = signup(owner, owner_email, "Owner workspace")
            owner_id = owner_account["workspace_id"]
            assert owner_account["workspace_role"] == "owner"
            invited = owner.post("/workspace/invitations", json={"email": f" {member_email.upper()} "})
            assert invited.status_code == 201 and invited.json()["email_sent"]
            assert deliveries == [(member_email, "Invitation to Owner workspace on pamoq")]
            invite_id = owner.get("/workspace/team").json()["sent"][0]["id"]
            invite_path = f"/workspace/invitations/{invite_id}"
            invite_url = invited.json()["url"]
            assert invite_url.endswith(f"/app/invitations/{invite_id}")
            assert all(invite_url in body for body in email_bodies[0])

            member_account = signup(member, member_email, "Member workspace")
            stranger_account = signup(stranger, stranger_email, "Stranger workspace")
            assert member_account["pending_invitations"] == 1
            assert stranger_account["pending_invitations"] == 0
            assert member.get(invite_path).json()["status"] == "pending"
            assert stranger.get(invite_path).status_code == 404
            assert stranger.post(f"/workspace/invitations/{invite_id}/accept").status_code == 404
            assert stranger.put("/workspace/active", json={"workspace_id": owner_id}).status_code == 404

            ds_id = str(uuid4())
            with psycopg.connect(APP_DB) as conn:
                conn.execute(
                    "INSERT INTO datasets (id, tenant_id, name, table_name, source, status) "
                    "VALUES (%s,%s,%s,%s,'upload','ready')",
                    (ds_id, owner_id, "Shared dataset", "shared_dataset"),
                )
            assert member.get(f"/datasets/{ds_id}").status_code == 404
            assert member.post(f"/workspace/invitations/{invite_id}/accept").status_code == 204
            assert member.post(f"/workspace/invitations/{invite_id}/accept").status_code == 404
            assert member.get(invite_path).json() == {
                "status": "accepted", "workspace_id": owner_id, "workspace": "Owner workspace", "expires_at": None,
            }
            assert member.get("/auth/me").json()["workspace_id"] == member_account["workspace_id"]
            assert stranger.get(invite_path).status_code == 404
            assert member.put("/workspace/active", json={"workspace_id": owner_id}).status_code == 204
            active = member.get("/auth/me").json()
            assert active["workspace_id"] == owner_id and active["workspace_role"] == "member"
            assert len(active["workspaces"]) == 2
            assert member.get(f"/datasets/{ds_id}").status_code == 200
            assert member.get("/datasets", headers={
                "X-Pamoq-Workspace": member_account["workspace_id"],
            }).status_code == 409
            assert member.patch("/workspace", json={"name": "Renamed"}).status_code == 403
            assert member.put("/workspace/models/primary", json={"provider": None}).status_code == 403
            assert member.delete(f"/datasets/{ds_id}").status_code == 403
            assert member.post("/workspace/invitations", json={"email": stranger_email}).status_code == 403
            assert member.get("/account/export").json()["workspace"]["name"] == "Member workspace"

            assert owner.delete(f"/workspace/members/{member_account['id']}").status_code == 204
            assert member.get(invite_path).status_code == 404
            assert member.get("/auth/me").json()["workspace_id"] == member_account["workspace_id"]
            assert member.get(f"/datasets/{ds_id}").status_code == 404

            assert owner.post("/workspace/invitations", json={"email": member_email}).status_code == 201
            new_invite = member.get("/workspace/team").json()["incoming"][0]["id"]
            assert new_invite != invite_id
            assert member.post(f"/workspace/invitations/{new_invite}/accept").status_code == 204
            assert member.put("/workspace/active", json={"workspace_id": owner_id}).status_code == 204
            assert member.request("DELETE", "/account", json={"confirm_email": member_email}).status_code == 204
            assert owner.get(f"/datasets/{ds_id}").status_code == 200
            for client, email in ((owner, owner_email), (stranger, stranger_email)):
                assert client.request("DELETE", "/account", json={"confirm_email": email}).status_code == 204
    finally:
        get_settings.cache_clear()
