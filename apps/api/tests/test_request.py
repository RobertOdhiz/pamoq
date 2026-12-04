import base64

import pytest

from pamoq.request import RequestError, prepare, split, summary


def roundtrip(raw: dict):
    config, secrets = split(raw)
    return prepare({"request": config}, secrets), config, secrets


def test_bearer():
    req, config, secrets = roundtrip({"auth": {"type": "bearer", "secret": "tok"}})
    assert req.headers["Authorization"] == "Bearer tok" and req.authenticated
    assert "tok" not in str(config) and secrets == {"auth": "tok"}


def test_api_key_in_custom_header_and_in_query():
    req, *_ = roundtrip({"auth": {"type": "api_key", "key_name": "X-Api-Token", "secret": "k1"}})
    assert req.headers == {"X-Api-Token": "k1"}
    req, *_ = roundtrip({"auth": {"type": "api_key", "key_in": "query", "key_name": "api_key", "secret": "k2"}})
    assert req.params == {"api_key": "k2"} and "Authorization" not in req.headers


def test_basic_auth():
    req, *_ = roundtrip({"auth": {"type": "basic", "username": "me", "secret": "pw"}})
    assert req.headers["Authorization"] == "Basic " + base64.b64encode(b"me:pw").decode()


def test_headers_params_and_secret_values():
    req, config, secrets = roundtrip({
        "headers": [{"name": "Accept", "value": "application/json"}, {"name": "X-Shop", "value": "s3cr3t", "secret": True}],
        "params": [{"name": "status", "value": "paid"}, {"name": "", "value": "dropped"}]})
    assert req.headers == {"Accept": "application/json", "X-Shop": "s3cr3t"} and req.params == {"status": "paid"}
    assert "s3cr3t" not in str(config) and secrets == {"header:X-Shop": "s3cr3t"}


@pytest.mark.parametrize("raw,msg", [
    ({"method": "POST"}, "always GET"),
    ({"method": "delete"}, "always GET"),
    ({"body": '{"report": "sales"}'}, "no body"),
    ({"auth": {"type": "bearer"}}, "Enter the token"),
])
def test_mistakes_and_non_get_requests_are_refused(raw, msg):
    with pytest.raises(RequestError, match=msg):
        split(raw)


def test_stored_post_settings_still_send_get():
    # a connection saved before GET-only stays readable, and never sends a body
    req = prepare({"request": {"method": "POST", "body": "{}", "params": [{"name": "a", "value": "1"}]}}, {})
    assert req.method == "GET" and req.params == {"a": "1"} and not hasattr(req, "json")


@pytest.mark.parametrize("name", ["Host", "Content-Length", "bad header"])
def test_unsafe_or_invalid_headers_rejected(name):
    with pytest.raises(ValueError):
        split({"headers": [{"name": name, "value": "x"}]})


def test_old_connections_keep_their_bearer_key():
    assert prepare({}, {"api_key": "old"}).headers == {"Authorization": "Bearer old"}


def test_summary_never_shows_secrets():
    config, _ = split({"auth": {"type": "api_key", "key_name": "X-Key", "secret": "zzz"},
                       "headers": [{"name": "A", "value": "1"}]})
    text = summary({"request": config})
    assert text == "GET · API key in the X-Key header · 1 header" and "zzz" not in text


def test_obviously_secret_names_are_always_encrypted():
    config, secrets = split({"headers": [{"name": "Authorization", "value": "Token abc"}],
                             "params": [{"name": "api_key", "value": "xyz"}]})
    assert secrets == {"header:Authorization": "Token abc", "param:api_key": "xyz"}
    assert "abc" not in str(config) and "xyz" not in str(config)
