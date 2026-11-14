import asyncio

import httpx
import respx

from pamoq.config import Settings
from pamoq.health import check_llm
from pamoq.metabase import BootstrapState, MetabaseClient, bootstrap

MB = "http://mb.test"


def settings(**kw) -> Settings:
    return Settings(metabase_url=MB, metabase_admin_password="pw", metabase_embedding_secret="s",
                    llm_base_url="http://llm.test/v1", **kw)


def run(coro):
    return asyncio.run(coro)


@respx.mock
def test_fresh_metabase_is_set_up_and_embedding_enabled():
    respx.get(f"{MB}/api/health").respond(json={"status": "ok"})
    respx.get(f"{MB}/api/session/properties").respond(
        json={"has-user-setup": False, "setup-token": "tok"})
    setup = respx.post(f"{MB}/api/setup").respond(json={"id": "sess"})
    respx.post(f"{MB}/api/session").respond(json={"id": "sess"})
    static = respx.put(f"{MB}/api/setting/enable-embedding-static").respond(204)
    secret = respx.put(f"{MB}/api/setting/embedding-secret-key").respond(204)
    respx.put(f"{MB}/api/setting/anon-tracking-enabled").respond(204)

    state = BootstrapState()
    run(bootstrap(MetabaseClient(settings()), state, poll=0))

    assert state.status == "configured", state.detail
    assert setup.calls.last.request.content.count(b'"token":"tok"') == 1
    assert static.called and secret.called
    assert secret.calls.last.request.headers["X-Metabase-Session"] == "sess"


@respx.mock
def test_already_set_up_skips_setup_and_falls_back_to_legacy_embedding_setting():
    respx.get(f"{MB}/api/health").respond(json={"status": "ok"})
    respx.get(f"{MB}/api/session/properties").respond(json={"has-user-setup": True})
    setup = respx.post(f"{MB}/api/setup")
    respx.post(f"{MB}/api/session").respond(json={"id": "sess"})
    respx.put(f"{MB}/api/setting/enable-embedding-static").respond(404)
    legacy = respx.put(f"{MB}/api/setting/enable-embedding").respond(204)
    respx.put(f"{MB}/api/setting/embedding-secret-key").respond(204)
    respx.put(f"{MB}/api/setting/anon-tracking-enabled").respond(204)

    state = BootstrapState()
    run(bootstrap(MetabaseClient(settings()), state, poll=0))

    assert state.status == "configured"
    assert not setup.called and legacy.called


@respx.mock
def test_bad_admin_password_reports_error():
    respx.get(f"{MB}/api/health").respond(json={"status": "ok"})
    respx.get(f"{MB}/api/session/properties").respond(json={"has-user-setup": True})
    respx.post(f"{MB}/api/session").respond(401, json={"errors": {"password": "bad"}})

    state = BootstrapState()
    run(bootstrap(MetabaseClient(settings()), state, poll=0))

    assert state.status == "error" and "login failed" in state.detail


@respx.mock
def test_metabase_never_healthy_times_out():
    respx.get(f"{MB}/api/health").mock(side_effect=httpx.ConnectError("down"))
    state = BootstrapState()
    run(bootstrap(MetabaseClient(settings()), state, wait_seconds=0, poll=0))
    assert state.status == "error"


@respx.mock
def test_llm_check_reports_missing_model_with_pull_hint():
    respx.get("http://llm.test/v1/models").respond(json={"data": [{"id": "other:1b"}]})
    r = run(check_llm(settings(llm_model="qwen2.5-coder:7b")))
    assert not r["ok"] and "ollama pull qwen2.5-coder:7b" in r["detail"]


@respx.mock
def test_llm_check_ok():
    respx.get("http://llm.test/v1/models").respond(json={"data": [{"id": "qwen2.5-coder:7b"}]})
    assert run(check_llm(settings(llm_model="qwen2.5-coder:7b")))["ok"]
