"""Incremental syncs for JSON APIs: fetch only records that are new or changed since the last sync.

The person names three things (all from the API's own documentation):
  cursor_field  a field that grows when a record changes: updated_at, modified, or an increasing id
  primary_key   the field that identifies a record (id), so a changed record replaces its old copy
  param         optional: the query parameter that asks for "changed since" (updated_since, since...)

pamoq loads with dlt's merge (upsert by primary key). After each sync it reads the newest cursor value
from the loaded table and sends it as `param` next time. Without a param, every page is still
downloaded but only merged, so nothing is duplicated. APIs don't report deletions, so once a week the
table is reloaded in full to drop records that are gone.
"""

import datetime as dt
import re

from pydantic import BaseModel, Field, ValidationError, field_validator

FULL_REFRESH = dt.timedelta(days=7)
FIELD = re.compile(r"^[A-Za-z_][A-Za-z0-9_\-]*(\.[A-Za-z_][A-Za-z0-9_\-]*){0,3}$")
PARAM = re.compile(r"^[A-Za-z0-9_\-.\[\]]{1,100}$")


class IncrementalError(ValueError):
    """Shown to the person."""


class Incremental(BaseModel):
    cursor_field: str = Field(max_length=200)
    primary_key: str = Field(default="id", max_length=100)
    param: str | None = Field(default=None, max_length=100)

    @field_validator("cursor_field")
    @classmethod
    def _cursor(cls, v: str) -> str:
        v = v.strip()
        if not FIELD.match(v):
            raise ValueError("Write the changed-at field as it appears in the data, e.g. updated_at or meta.updated.")
        return v

    @field_validator("primary_key")
    @classmethod
    def _key(cls, v: str) -> str:
        v = v.strip() or "id"
        if not FIELD.match(v) or "." in v:
            raise ValueError("Write the ID field as it appears in each record, e.g. id.")
        return v

    @field_validator("param")
    @classmethod
    def _param(cls, v: str | None) -> str | None:
        v = (v or "").strip() or None
        if v and not PARAM.match(v):
            raise ValueError("The query parameter can only use letters, digits, _ - . [ ].")
        return v


def parse(value) -> dict | None:
    """Form value → stored config, or None when incremental syncing is off."""
    if not isinstance(value, dict) or not value.get("enabled"):
        return None
    try:
        inc = Incremental.model_validate(value)
    except ValidationError as e:
        raise IncrementalError(str(e.errors()[0].get("msg", "Check the incremental settings.")).removeprefix("Value error, ")) from None
    return inc.model_dump()


def column_name(field: str) -> str:
    """The column dlt makes of a field: snake_case, nested parts joined with __."""
    from dlt.common.normalizers.naming.snake_case import NamingConvention
    naming = NamingConvention()
    return "__".join(naming.normalize_identifier(part) for part in field.split("."))


def as_param(value) -> str | None:
    """A cursor value as APIs expect it in a query string (ISO 8601 for times, in UTC)."""
    if value is None:
        return None
    if isinstance(value, dt.datetime):
        if value.tzinfo:
            value = value.astimezone(dt.UTC)
        return value.replace(tzinfo=None).isoformat(timespec="seconds") + "Z"
    if isinstance(value, dt.date):
        return value.isoformat()
    return str(value)


def full_refresh_due(state: dict, now: dt.datetime) -> bool:
    last = state.get("full_at")
    return not last or now - dt.datetime.fromisoformat(last) >= FULL_REFRESH
