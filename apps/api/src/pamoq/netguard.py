"""Stops user-supplied URLs from reaching internal services (SSRF protection).

The "JSON or CSV link" connector fetches whatever address a user types, from inside our network.
Without this, a user could point it at http://api:8000, the database, or a cloud metadata
endpoint (169.254.169.254). Every request is checked, including redirects and follow-up pages.
"""

import asyncio
import ipaddress
import socket
from urllib.parse import urlsplit

import httpx
import requests


class UnsafeURL(ValueError):
    pass


# pamoq only fetches data to analyse it: any other method could change something on the other side,
# so it's refused here, for every request to a user-supplied address, whatever the API would allow
ALLOWED_METHODS = {"GET"}


def check_method(method: str) -> None:
    if method.upper() not in ALLOWED_METHODS:
        raise UnsafeURL(f"pamoq only reads data, so it only sends GET requests (not {method.upper()}).")


def _resolve(host: str) -> list[str]:
    try:
        return sorted({info[4][0] for info in socket.getaddrinfo(host, None)})
    except socket.gaierror:
        raise UnsafeURL(f"Couldn't find the server “{host}”. Check the address.") from None


def check_public_url(url: str) -> None:
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https"):
        raise UnsafeURL("Only http and https addresses are supported.")
    host = parts.hostname
    if not host:
        raise UnsafeURL("Enter a full address, like https://example.com/data.csv")
    for addr in _resolve(host):
        ip = ipaddress.ip_address(addr.split("%")[0])
        if not ip.is_global or ip.is_multicast:
            raise UnsafeURL("That address points to a private or internal network, which pamoq "
                            "can't reach for security reasons. Use a public address.")


async def httpx_guard(request: httpx.Request) -> None:
    """httpx event hook: runs before every request, redirects included."""
    check_method(request.method)
    await asyncio.to_thread(check_public_url, str(request.url))


class GuardedSession(requests.Session):
    """requests session for dlt that checks every request (redirects call send() again)."""

    def send(self, request, **kwargs):
        check_method(request.method)
        check_public_url(request.url)
        return super().send(request, **kwargs)
