"""How pamoq calls an API, configured the way Postman does: auth, headers and query parameters.

GET only: pamoq fetches data to analyse it and never sends anything that could change data on the
other side. Other methods are refused here and again by the network guard on every request.

The connection stores the shape in plain config and every secret value (tokens, passwords, header or
parameter values marked secret) encrypted in the vault, keyed by where it goes:
  auth          the token / API key / Basic password
  header:<name> a secret header value
  param:<name>  a secret query-parameter value
"""

import base64
import re
from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, Field, field_validator

TOKEN_RE = re.compile(r"^[!#$%&'*+.^_`|~0-9A-Za-z-]{1,100}$")      # RFC 7230 header names
SECRET_NAMES = re.compile(r"auth|cookie|key|token|secret|passw|signature|session", re.IGNORECASE)
FORBIDDEN_HEADERS = {"host", "content-length", "transfer-encoding", "connection", "upgrade", "te",
                     "proxy-authorization", "proxy-connection"}


class RequestError(ValueError):
    """Shown to the user."""


class KeyValue(BaseModel):
    name: str = Field(max_length=100)
    value: str = Field(default="", max_length=4000)
    secret: bool = False


class Auth(BaseModel):
    type: Literal["none", "bearer", "api_key", "basic"] = "none"
    key_name: str = Field(default="X-API-Key", max_length=100)        # api_key: header or parameter name
    key_in: Literal["header", "query"] = "header"
    username: str = Field(default="", max_length=200)                 # basic
    secret: str = Field(default="", max_length=4000)                  # token / key / password (moved to the vault)


class RequestSpec(BaseModel):
    method: Literal["GET"] = "GET"
    auth: Auth = Field(default_factory=Auth)
    headers: list[KeyValue] = Field(default_factory=list, max_length=30)
    params: list[KeyValue] = Field(default_factory=list, max_length=30)

    @field_validator("headers")
    @classmethod
    def valid_headers(cls, v: list[KeyValue]) -> list[KeyValue]:
        for h in v:
            if h.name and not TOKEN_RE.match(h.name):
                raise ValueError(f"“{h.name}” isn't a valid header name.")
            if h.name.lower() in FORBIDDEN_HEADERS:
                raise ValueError(f"The {h.name} header is set by pamoq and can't be changed.")
        return v


@dataclass
class Prepared:
    method: str
    headers: dict[str, str] = field(default_factory=dict)
    params: dict[str, str] = field(default_factory=dict)
    authenticated: bool = False      # a key, token or password is sent (for clearer error messages)


def split(raw: dict | None) -> tuple[dict, dict[str, str]]:
    """Form value → (config to store in plain, secrets to encrypt). Secret values never stay in config."""
    raw = dict(raw or {})
    method = str(raw.pop("method", "GET") or "GET").upper()
    if method != "GET":
        raise RequestError(f"pamoq only fetches data, so requests are always GET (not {method}).")
    if str(raw.pop("body", "") or "").strip():
        raise RequestError("pamoq only sends GET requests, which have no body. Use query parameters instead.")
    spec = RequestSpec.model_validate(raw)
    secrets: dict[str, str] = {}
    if spec.auth.type != "none":
        if not spec.auth.secret.strip():
            raise RequestError({"bearer": "Enter the token.", "api_key": "Enter the API key.",
                                "basic": "Enter the password."}[spec.auth.type])
        secrets["auth"] = spec.auth.secret.strip()
        spec.auth.secret = ""
        if spec.auth.type == "api_key" and not spec.auth.key_name.strip():
            raise RequestError("Enter the name of the header or parameter the key goes in.")
    for kind, items in (("header", spec.headers), ("param", spec.params)):
        for kv in items:
            kv.secret = kv.secret or bool(SECRET_NAMES.search(kv.name))   # never store these in plain text
            if kv.secret and kv.value:
                secrets[f"{kind}:{kv.name}"] = kv.value
                kv.value = ""
    spec.headers = [h for h in spec.headers if h.name.strip()]
    spec.params = [p for p in spec.params if p.name.strip()]
    return spec.model_dump(), secrets


def prepare(config: dict, secrets: dict[str, str]) -> Prepared:
    """Stored config + decrypted secrets → what goes on the wire. Older connections with only an
    `api_key` secret keep working as a Bearer token. Always GET, whatever was stored."""
    stored = {k: v for k, v in (config.get("request") or {}).items() if k not in ("method", "body")}
    spec = RequestSpec.model_validate(stored)
    out = Prepared(method=spec.method)
    for h in spec.headers:
        out.headers[h.name] = secrets.get(f"header:{h.name}", "") if h.secret else h.value
    for p in spec.params:
        out.params[p.name] = secrets.get(f"param:{p.name}", "") if p.secret else p.value
    token = secrets.get("auth") or ""
    out.authenticated = bool(token or secrets.get("api_key"))
    if spec.auth.type == "bearer" or (spec.auth.type == "none" and secrets.get("api_key")):
        out.headers["Authorization"] = f"Bearer {token or secrets.get('api_key', '')}"
    elif spec.auth.type == "api_key":
        (out.headers if spec.auth.key_in == "header" else out.params)[spec.auth.key_name.strip()] = token
    elif spec.auth.type == "basic":
        pair = f"{spec.auth.username}:{token}".encode()
        out.headers["Authorization"] = "Basic " + base64.b64encode(pair).decode()
    return out


def summary(config: dict) -> str:
    """How a connection authenticates, in words (secrets never included)."""
    spec = RequestSpec.model_validate({k: v for k, v in (config.get("request") or {}).items() if k not in ("method", "body")})
    a = spec.auth
    words = {"none": "No auth", "bearer": "Bearer token", "basic": f"Basic auth as {a.username}",
             "api_key": f"API key in the {a.key_name} {'header' if a.key_in == 'header' else 'parameter'}"}[a.type]
    extra = [f"{len(spec.headers)} header{'s' if len(spec.headers) != 1 else ''}"] if spec.headers else []
    extra += [f"{len(spec.params)} parameter{'s' if len(spec.params) != 1 else ''}"] if spec.params else []
    return " · ".join([spec.method, words, *extra])
