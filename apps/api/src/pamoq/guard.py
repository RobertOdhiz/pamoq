"""Request-level protections: password policy, rate limits, cross-site request checks, headers."""

import re
import time
from collections import defaultdict, deque
from ipaddress import ip_address
from urllib.parse import urlsplit

from fastapi import HTTPException, Request
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

# --- passwords ----------------------------------------------------------------------------------
# NIST SP 800-63B: favour length over composition rules, block common/breached passwords, allow
# all characters and long passphrases, no forced periodic changes.

MIN_PASSWORD = 12
MAX_PASSWORD = 128
COMMON = {
    "password", "password1", "password123", "passw0rd", "123456789012", "1234567890",
    "qwertyuiop", "qwerty123456", "iloveyou", "letmein123", "welcome123", "admin123456",
    "changeme123", "football123", "monkey123456", "sunshine123", "princess123", "dragon123456",
    "baseball123", "abc123456789", "trustno1trustno1", "000000000000", "111111111111",
    "123123123123", "passwordpassword", "qwertyqwerty", "asdfghjkl123", "zxcvbnm12345",
    "nairobi12345", "kenya1234567", "lagos1234567", "nigeria12345", "johannesburg", "africa123456",
    "mpesa1234567", "safaricom123", "jesus1234567", "godisgood123", "blessed12345",
}


def password_problems(password: str, email: str = "", name: str = "") -> list[str]:
    """Plain-language problems with a password; empty list means it's acceptable."""
    problems = []
    if len(password) < MIN_PASSWORD:
        problems.append(f"Use at least {MIN_PASSWORD} characters. A short phrase is easiest to remember.")
    if len(password) > MAX_PASSWORD:
        problems.append(f"Use at most {MAX_PASSWORD} characters.")
    lowered = password.lower()
    if lowered in COMMON or re.fullmatch(r"(.)\1+", password) or re.fullmatch(r"\d+", password):
        problems.append("This password is too common or too easy to guess.")
    local = email.split("@")[0].lower()
    if len(local) >= 4 and local in lowered:
        problems.append("Don't include your email address in your password.")
    for part in name.lower().split():
        if len(part) >= 4 and part in lowered:
            problems.append("Don't include your name in your password.")
            break
    return problems


# --- rate limits --------------------------------------------------------------------------------

class RateLimiter:
    """Sliding-window limits per key, in memory (one api process; move to Redis when scaling out)."""

    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str, limit: int, window_s: float) -> None:
        now = time.monotonic()
        hits = self._hits[key]
        while hits and hits[0] <= now - window_s:
            hits.popleft()
        if len(hits) >= limit:
            retry = int(window_s - (now - hits[0])) + 1
            raise HTTPException(429, "Too many attempts. Please wait a few minutes and try again.",
                                headers={"Retry-After": str(retry)})
        hits.append(now)


limiter = RateLimiter()


def client_ip(request: Request) -> str:
    """The browser's IP. Only trust X-Forwarded-For when the request came from our own proxy."""
    peer = request.client.host if request.client else "unknown"
    try:
        from_proxy = ip_address(peer).is_private or ip_address(peer).is_loopback
    except ValueError:
        from_proxy = False
    forwarded = request.headers.get("x-forwarded-for", "")
    if from_proxy and forwarded:
        return forwarded.split(",")[0].strip()
    return peer


# --- cross-site requests & headers ----------------------------------------------------------------

UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


class SecurityMiddleware(BaseHTTPMiddleware):
    """Rejects state-changing requests sent by other websites (CSRF defence in addition to
    SameSite cookies) and adds security headers to every API response."""

    def __init__(self, app, allowed_origins: list[str]):
        super().__init__(app)
        self.allowed = {o.rstrip("/") for o in allowed_origins}

    async def dispatch(self, request: Request, call_next):
        if request.method in UNSAFE_METHODS:
            origin = request.headers.get("origin")
            if not origin and (referer := request.headers.get("referer")):
                parts = urlsplit(referer)
                origin = f"{parts.scheme}://{parts.netloc}"
            # Browsers always send Origin on cross-site POSTs; non-browser clients (no cookie
            # session from a victim) may omit it.
            if origin and origin.rstrip("/") not in self.allowed:
                return JSONResponse({"detail": "Request blocked: it came from another website."},
                                    status_code=403)
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Cache-Control", "no-store")
        response.headers.setdefault("X-Frame-Options", "DENY")
        return response
