"""Seasonal festival lookup for the Living README panel.

The festival calendar is a fixed table in ``festivals.json`` — lunar
festivals are looked up, never computed (see the ``_note`` at the top of
the JSON file).  This module is stdlib-only and side-effect free apart
from reading that data file once, lazily, on first use.

Active window: a festival is active from 2 days before its start date
to 2 days after its end date (single-day festivals: date +/- 2 days).
``active_festival`` returns ``(entry, window)`` where ``entry`` is a
copy of the table entry with its dates resolved for the requested year
(``date``/``end`` ISO strings plus ``year``) and ``window`` is
``{"start": ..., "end": ...}`` ISO dates of the +/-2-day window — or
``(None, None)`` when nothing is active.

Precedence when several festivals cover the same day (deterministic):
an entry whose actual date range contains the day beats one that only
reaches it through the +/-2-day window; among equal cases table order
wins — the table is curated India-first, so e.g. Durga Puja beats
Oktoberfest on their overlap days.
"""

from __future__ import annotations

import copy
import json
from datetime import date, timedelta
from pathlib import Path

# Days either side of a festival's dates during which it counts as active.
WINDOW_DAYS = 2

PARTICLE_KINDS = (
    "diyas",
    "fireworks",
    "lanterns",
    "petals",
    "snow",
    "confetti",
    "rangoli",
)

# Years the shipped table covers; entries are not required to cover
# every year, but the shipped table does (checked in tests).
TABLE_YEARS = ("2025", "2026", "2027")

_DATA_PATH = Path(__file__).with_name("festivals.json")

_cache: list[dict] | None = None


class FestivalDataError(ValueError):
    """The festival table is missing or malformed."""


def _parse_date(value: object, where: str) -> date:
    if not isinstance(value, str):
        raise FestivalDataError(f"{where}: date must be an ISO string, got {value!r}")
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise FestivalDataError(f"{where}: bad ISO date {value!r}") from exc


def _validate_entry(entry: dict, index: int) -> None:
    where = f"festivals[{index}] ({entry.get('id', '?')})"
    for field in ("id", "name", "region", "dates", "colours", "particle", "blurb"):
        if field not in entry:
            raise FestivalDataError(f"{where}: missing field {field!r}")
    if not isinstance(entry["id"], str) or not entry["id"]:
        raise FestivalDataError(f"{where}: 'id' must be a non-empty string")
    if not isinstance(entry["dates"], dict) or not entry["dates"]:
        raise FestivalDataError(f"{where}: 'dates' must be a non-empty object")
    for year, value in entry["dates"].items():
        if isinstance(value, str):
            _parse_date(value, f"{where} dates[{year}]")
        elif isinstance(value, dict):
            start = _parse_date(value.get("start"), f"{where} dates[{year}].start")
            end = _parse_date(value.get("end"), f"{where} dates[{year}].end")
            if end < start:
                raise FestivalDataError(
                    f"{where} dates[{year}]: end {end} before start {start}"
                )
        else:
            raise FestivalDataError(
                f"{where} dates[{year}]: must be a date string or "
                f"{{start, end}}, got {value!r}"
            )
    colours = entry["colours"]
    if (
        not isinstance(colours, list)
        or len(colours) != 3
        or any(not isinstance(c, str) or not c.startswith("#") for c in colours)
    ):
        raise FestivalDataError(f"{where}: 'colours' must be 3 hex strings")
    if entry["particle"] not in PARTICLE_KINDS:
        raise FestivalDataError(
            f"{where}: unknown particle {entry['particle']!r} "
            f"(allowed: {', '.join(PARTICLE_KINDS)})"
        )
    if not isinstance(entry.get("approximate", False), bool):
        raise FestivalDataError(f"{where}: 'approximate' must be a bool")


def load_festivals() -> list[dict]:
    """Return a deep copy of the festival table (cached parse)."""
    global _cache
    if _cache is None:
        try:
            raw = json.loads(_DATA_PATH.read_text(encoding="utf-8"))
        except OSError as exc:
            raise FestivalDataError(
                f"festival table {_DATA_PATH} is unreadable: {exc}"
            ) from exc
        except json.JSONDecodeError as exc:
            raise FestivalDataError(
                f"festival table {_DATA_PATH} is not valid JSON: {exc}"
            ) from exc
        if not isinstance(raw, dict) or not isinstance(raw.get("festivals"), list):
            raise FestivalDataError(
                f"festival table {_DATA_PATH}: expected "
                "{'festivals': [...]} at the top level"
            )
        entries = raw["festivals"]
        seen: set[str] = set()
        for index, entry in enumerate(entries):
            if not isinstance(entry, dict):
                raise FestivalDataError(f"festivals[{index}]: not an object")
            _validate_entry(entry, index)
            if entry["id"] in seen:
                raise FestivalDataError(f"duplicate festival id {entry['id']!r}")
            seen.add(entry["id"])
        _cache = entries
    return copy.deepcopy(_cache)


def _resolve(entry: dict, year: int) -> tuple[date, date] | None:
    """Resolve one entry's dates for ``year`` -> (start, end), or None."""
    value = entry["dates"].get(str(year))
    if value is None:
        return None
    if isinstance(value, str):
        day = _parse_date(value, f"{entry['id']} dates[{year}]")
        return day, day
    start = _parse_date(value.get("start"), f"{entry['id']} dates[{year}].start")
    end = _parse_date(value.get("end"), f"{entry['id']} dates[{year}].end")
    return start, end


def active_festival(
    year: int,
    month: int,
    day: int,
    festivals: list[dict] | None = None,
) -> tuple[dict | None, dict | None]:
    """Find the active festival for a date.

    Returns ``(entry, window)`` per the module docstring, or
    ``(None, None)``.  ``festivals`` is an injectable table (tests use
    it for synthetic overlaps); the shipped table is used by default.
    Invalid dates (e.g. day 0, month 13, Feb 30) simply match nothing.
    """
    try:
        today = date(year, month, day)
    except (ValueError, TypeError, OverflowError):
        return None, None
    entries = festivals if festivals is not None else load_festivals()

    candidates: list[tuple[int, int, dict, dict]] = []
    for index, entry in enumerate(entries):
        resolved = _resolve(entry, year)
        if resolved is None:
            continue
        start, end = resolved
        window_start = start - timedelta(days=WINDOW_DAYS)
        window_end = end + timedelta(days=WINDOW_DAYS)
        if not (window_start <= today <= window_end):
            continue
        in_range = 0 if start <= today <= end else 1
        window = {"start": window_start.isoformat(), "end": window_end.isoformat()}
        candidates.append((in_range, index, entry, window))
    if not candidates:
        return None, None

    candidates.sort(key=lambda c: (c[0], c[1]))
    _, _, entry, window = candidates[0]
    start, end = _resolve(entry, year)  # type: ignore[arg-type]
    resolved_entry = copy.deepcopy(entry)
    resolved_entry["year"] = year
    resolved_entry["date"] = start.isoformat()
    resolved_entry["end"] = end.isoformat()
    resolved_entry["dates"] = {str(year): entry["dates"][str(year)]}
    return resolved_entry, window
