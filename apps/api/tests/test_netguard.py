import pytest
import requests

from pamoq.netguard import GuardedSession, UnsafeURL, check_public_url


@pytest.mark.parametrize("url", [
    "http://127.0.0.1:8000/health",
    "http://localhost:3030/api/user",
    "http://169.254.169.254/latest/meta-data/",   # cloud metadata
    "http://10.0.0.5/",
    "http://192.168.1.1/admin",
    "http://172.17.0.1/",
    "http://[::1]/",
    "http://0.0.0.0/",
    "ftp://example.com/file.csv",
    "file:///etc/passwd",
    "http://definitely-not-a-real-host.invalid/",
])
def test_blocks_internal_and_odd_addresses(url):
    with pytest.raises(UnsafeURL):
        check_public_url(url)


def test_allows_public_ip():
    check_public_url("https://8.8.8.8/data.json")


def test_dlt_session_blocks_before_sending():
    with pytest.raises(UnsafeURL):
        GuardedSession().send(requests.Request("GET", "http://127.0.0.1:5432/").prepare())


def test_redirect_to_internal_address_is_blocked(monkeypatch):
    """A public URL that redirects to cloud metadata must not be followed."""
    import asyncio

    import respx

    from pamoq import connectors, netguard

    real = netguard._resolve
    monkeypatch.setattr(netguard, "_resolve",
                        lambda host: ["93.184.215.14"] if host == "public.example" else real(host))
    with respx.mock:
        respx.get("https://public.example/data").respond(
            302, headers={"Location": "http://169.254.169.254/latest/meta-data/"})
        metadata = respx.get("http://169.254.169.254/latest/meta-data/").respond(200, text="secret")
        with pytest.raises(connectors.ConnectorError, match="private or internal"):
            asyncio.run(connectors.get("url").test({"url": "https://public.example/data"}, {}))
        assert not metadata.called


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"])
def test_only_get_leaves_pamoq(method):
    from pamoq.netguard import check_method
    with pytest.raises(UnsafeURL, match="only sends GET"):
        check_method(method)
    check_method("get")


def test_guarded_session_refuses_other_methods():
    import requests

    from pamoq.netguard import GuardedSession
    with pytest.raises(UnsafeURL):
        GuardedSession().send(requests.Request("POST", "https://example.com/x").prepare())


@pytest.mark.parametrize("method", ["POST", "DELETE"])
def test_httpx_hook_refuses_other_methods(method):
    import asyncio

    import httpx

    from pamoq.netguard import httpx_guard
    with pytest.raises(UnsafeURL):
        asyncio.run(httpx_guard(httpx.Request(method, "https://example.com/x")))
