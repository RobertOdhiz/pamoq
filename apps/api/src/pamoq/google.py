"""Read private Google Sheets through a service account.

Users share a sheet with a service account's email (Viewer), and pamoq reads it with the Sheets API.
The account is either pamoq's own (set by the operator) or one the workspace adds in Settings.
Tokens come from Google's standard service-account flow: a JWT signed with the account's private key
is exchanged for a short-lived, read-only access token.
"""

import csv
import io
import json
import time
from urllib.parse import quote

import httpx
import jwt

SCOPE = "https://www.googleapis.com/auth/spreadsheets.readonly"
SHEETS_API = "https://sheets.googleapis.com/v4/spreadsheets"
TIMEOUT = 30.0

_tokens: dict[str, tuple[str, float]] = {}   # client_email -> (token, expires_at)


class GoogleError(ValueError):
    """Message is shown to the user."""


def parse_key(raw: str | dict) -> dict:
    """Validates a service-account JSON key file and returns the parts pamoq needs."""
    try:
        info = json.loads(raw) if isinstance(raw, str) else raw
    except json.JSONDecodeError:
        raise GoogleError("That isn't a valid JSON key file.") from None
    if not isinstance(info, dict) or info.get("type") != "service_account":
        raise GoogleError("This isn't a service-account key. In Google Cloud, create one under "
                          "IAM → Service accounts → Keys → Add key → JSON.")
    missing = [k for k in ("client_email", "private_key", "token_uri") if not info.get(k)]
    if missing:
        raise GoogleError(f"The key file is missing {', '.join(missing)}.")
    return {k: info[k] for k in ("client_email", "private_key", "private_key_id", "token_uri",
                                 "project_id") if k in info}


async def access_token(info: dict, transport: httpx.AsyncBaseTransport | None = None) -> str:
    cached = _tokens.get(info["client_email"])
    if cached and cached[1] > time.time() + 60:
        return cached[0]
    now = int(time.time())
    try:
        assertion = jwt.encode(
            {"iss": info["client_email"], "scope": SCOPE, "aud": info["token_uri"],
             "iat": now, "exp": now + 3600},
            info["private_key"], algorithm="RS256",
            headers={"kid": info["private_key_id"]} if info.get("private_key_id") else None)
    except (ValueError, TypeError) as e:
        raise GoogleError("The key file's private key is damaged. Download a new key.") from e
    async with httpx.AsyncClient(timeout=TIMEOUT, transport=transport) as http:
        r = await http.post(info["token_uri"], data={
            "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer", "assertion": assertion})
    if r.status_code != 200:
        raise GoogleError("Google didn't accept this service account. The key may have been "
                          "deleted or disabled. Create a new key and add it again.")
    body = r.json()
    _tokens[info["client_email"]] = (body["access_token"], now + int(body.get("expires_in", 3600)))
    return body["access_token"]


def _api_error(r: httpx.Response, email: str) -> GoogleError:
    text = r.text
    if r.status_code == 403 and ("has not been used" in text or "SERVICE_DISABLED" in text):
        return GoogleError("The Google Sheets API is turned off for this service account's "
                           "project. Turn it on in Google Cloud → APIs & Services → Library → "
                           "Google Sheets API, then try again.")
    if r.status_code in (403, 401):
        return GoogleError(f"pamoq can't open this sheet yet. Share it with {email} "
                           "(Viewer access is enough) and try again.")
    if r.status_code == 404:
        return GoogleError("That sheet doesn't exist. Check the link.")
    return GoogleError(f"Google Sheets returned an error ({r.status_code}). Try again shortly.")


async def fetch_sheet_csv(info: dict, spreadsheet_id: str, gid: int | None,
                          transport: httpx.AsyncBaseTransport | None = None) -> tuple[bytes, str]:
    """Returns (CSV bytes, tab title) for the tab with this gid (first tab if None)."""
    token = await access_token(info, transport)
    headers = {"Authorization": f"Bearer {token}"}
    async with httpx.AsyncClient(timeout=TIMEOUT, transport=transport, headers=headers) as http:
        try:
            meta = await http.get(f"{SHEETS_API}/{spreadsheet_id}",
                                  params={"fields": "properties.title,sheets.properties(sheetId,title)"})
        except httpx.HTTPError:
            raise GoogleError("Couldn't reach Google Sheets. Check your connection.") from None
        if meta.status_code != 200:
            raise _api_error(meta, info["client_email"])
        tabs = [s["properties"] for s in meta.json().get("sheets", [])]
        if not tabs:
            raise GoogleError("This spreadsheet has no tabs.")
        tab = next((t for t in tabs if gid is not None and t["sheetId"] == gid), tabs[0])
        values = await http.get(f"{SHEETS_API}/{spreadsheet_id}/values/{quote(tab['title'], safe='')}",
                                params={"valueRenderOption": "FORMATTED_VALUE"})
        if values.status_code != 200:
            raise _api_error(values, info["client_email"])
    rows = values.json().get("values", [])
    if not rows:
        raise GoogleError(f"The tab “{tab['title']}” is empty.")
    width = max(len(r) for r in rows)
    out = io.StringIO()
    writer = csv.writer(out)
    for r in rows:
        writer.writerow(list(r) + [""] * (width - len(r)))
    return out.getvalue().encode(), tab["title"]


PREVIEW_RANGE = "A1:ZZ500"    # enough to judge a tab without downloading all of it


def _a1(title: str, cells: str = "") -> str:
    """A1 range for a tab, quoting the title the way Sheets expects ('Sales ''25'!A1:B2)."""
    return "'" + title.replace("'", "''") + "'" + (f"!{cells}" if cells else "")


async def _get(http: httpx.AsyncClient, url: str, email: str, **params) -> dict:
    try:
        r = await http.get(url, params=params)
    except httpx.HTTPError:
        raise GoogleError("Couldn't reach Google Sheets. Check your connection.") from None
    if r.status_code != 200:
        raise _api_error(r, email)
    return r.json()


async def list_tabs(info: dict, spreadsheet_id: str, transport: httpx.AsyncBaseTransport | None = None
                    ) -> tuple[str, list[dict]]:
    """(spreadsheet title, [{gid, title, hidden, rows: [[...]] up to 500}]) in the sheet's tab order."""
    token = await access_token(info, transport)
    async with httpx.AsyncClient(timeout=TIMEOUT, transport=transport,
                                 headers={"Authorization": f"Bearer {token}"}) as http:
        meta = await _get(http, f"{SHEETS_API}/{spreadsheet_id}", info["client_email"],
                          fields="properties.title,sheets.properties(sheetId,title,hidden,sheetType)")
        tabs = [s["properties"] for s in meta.get("sheets", [])
                if s["properties"].get("sheetType", "GRID") == "GRID"]      # charts-only tabs have no cells
        if not tabs:
            raise GoogleError("This spreadsheet has no tabs with cells.")
        values = await _get(http, f"{SHEETS_API}/{spreadsheet_id}/values:batchGet", info["client_email"],
                            ranges=[_a1(t["title"], PREVIEW_RANGE) for t in tabs],
                            valueRenderOption="FORMATTED_VALUE")
    ranges = values.get("valueRanges", [])
    return meta.get("properties", {}).get("title", ""), [
        {"gid": t["sheetId"], "title": t["title"], "hidden": bool(t.get("hidden")),
         "rows": (ranges[i].get("values", []) if i < len(ranges) else [])}
        for i, t in enumerate(tabs)]


def to_csv(rows: list[list]) -> bytes:
    width = max((len(r) for r in rows), default=0)
    out = io.StringIO()
    writer = csv.writer(out)
    for r in rows:
        writer.writerow(list(r) + [""] * (width - len(r)))
    return out.getvalue().encode()


async def fetch_tabs(info: dict, spreadsheet_id: str, titles: list[str],
                     transport: httpx.AsyncBaseTransport | None = None) -> dict[str, list[list]]:
    """All values of several tabs in one request: {title: rows}."""
    token = await access_token(info, transport)
    async with httpx.AsyncClient(timeout=TIMEOUT, transport=transport,
                                 headers={"Authorization": f"Bearer {token}"}) as http:
        values = await _get(http, f"{SHEETS_API}/{spreadsheet_id}/values:batchGet", info["client_email"],
                            ranges=[_a1(t) for t in titles], valueRenderOption="FORMATTED_VALUE")
    ranges = values.get("valueRanges", [])
    return {t: (ranges[i].get("values", []) if i < len(ranges) else []) for i, t in enumerate(titles)}
