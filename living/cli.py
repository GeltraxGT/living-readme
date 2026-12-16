"""Command line interface for the Living README panel.

Usage (see CONTRACT.md):

    python -m living generate [--out assets/living.svg]
                              [--state-out assets/state.json]
                              [--data snapshot.json |
                               --preset calm|busy|storm|night |
                               --fetch]
                              [--username GeltraxGT]
                              [--season winter|spring|summer|monsoon|autumn]
                              [--festival diwali]
                              [--date 2026-11-08]

With no source flag, ``generate`` fetches real activity (same as
``--fetch``). Exit codes: 0 success, 2 usage/input error,
1 runtime failure.

Preview overrides (``--season``, ``--festival``, ``--date``) only change
the season/festival presentation of the generated state; they never
touch the activity numbers, and they never change ``simulated``. The
festival table lives in ``FESTIVALS`` below (anchor dates for 2026-27,
checked against published Indian festival calendars; lunar dates can
shift by a day with moon sighting — see README). ``--date`` is read as
an IST calendar date: its month sets the season and, within two days
either side of a festival anchor, the festival too. An explicit
``--festival`` wins over a ``--date`` festival, and an explicit
``--season`` wins over both; a festival otherwise sets the season from
its own anchor date, so a festival preview always shows in-season.

The sibling modules (``living.state``, ``living.render``,
``living.fetch``) are imported lazily inside the command so that
``--help`` and usage errors work even before they exist, and so tests
can substitute fakes via ``sys.modules``. This module never reads or
prints credentials; ``living.fetch`` owns token handling.
"""

from __future__ import annotations

import argparse
import datetime
import importlib
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Any, Optional, Sequence

__all__ = ["main", "build_parser", "SEASONS", "FESTIVALS"]

PRESET_NAMES = ("calm", "busy", "storm", "night")
DEFAULT_USERNAME = "GeltraxGT"
DEFAULT_OUT = "assets/living.svg"
DEFAULT_STATE_OUT = "assets/state.json"

# Five preview seasons. living.state itself maps months to four India
# seasons and never returns "spring" (CONTRACT.md); the CLI preview
# mapping below splits March-April out as spring so the demo can show
# all five, and --season always overrides whatever state computed.
SEASONS = ("winter", "spring", "summer", "monsoon", "autumn")
_SEASON_BY_MONTH = {
    12: "winter", 1: "winter", 2: "winter",
    3: "spring", 4: "spring",
    5: "summer",
    6: "monsoon", 7: "monsoon", 8: "monsoon", 9: "monsoon",
    10: "autumn", 11: "autumn",
}

# Days either side of a festival anchor date during which the festival
# is the active theme (and overrides the season). The window is
# deliberate: lunar/regional dates can be a day out, and multi-day
# festivals (Diwali, Durga Puja) span several days around the anchor.
FESTIVAL_WINDOW_DAYS = 2

# Festival table for CLI previews and the web demo (web/demo.js mirrors
# this table by hand; if either changes, update the other and note it in
# README). Anchor dates are the main day of each festival, verified
# against published Indian festival calendars for 2026-27:
# Diwali 2026-11-08 / 2027-10-29, Holi 2026-03-04 / 2027-03-22,
# Eid al-Fitr 2026-03-20 / 2027-03-10 (moon-sighting dependent),
# Onam 2026-08-26 / 2027-09-12, Raksha Bandhan 2026-08-28 /
# 2027-08-17, Janmashtami 2026-09-04 / 2027-08-25, Durga Puja
# (Maha Ashtami) 2026-10-19 / 2027-10-07, Makar Sankranti
# 2026/2027-01-14, Christmas 25 Dec every year. Only 2026-27 are
# listed: lunar festivals drift ~11 days a year, so older/newer years
# need new anchor dates rather than arithmetic. "date" in generated
# state is the anchor date, not the --date that matched it.
FESTIVALS: tuple[dict, ...] = (
    {
        "id": "makar-sankranti",
        "name": "Makar Sankranti",
        "region": "Pan-India",
        "aliases": ("pongal",),
        "dates": ("2026-01-14", "2027-01-14"),
    },
    {
        "id": "holi",
        "name": "Holi",
        "region": "Pan-India",
        "aliases": (),
        "dates": ("2026-03-04", "2027-03-22"),
    },
    {
        "id": "eid-al-fitr",
        "name": "Eid al-Fitr",
        "region": "Pan-India",
        "aliases": ("eid", "id-ul-fitr", "ramzan-id"),
        "dates": ("2026-03-20", "2027-03-10"),
    },
    {
        "id": "onam",
        "name": "Onam",
        "region": "Kerala",
        "aliases": (),
        "dates": ("2026-08-26", "2027-09-12"),
    },
    {
        "id": "raksha-bandhan",
        "name": "Raksha Bandhan",
        "region": "North India",
        "aliases": ("rakhi",),
        "dates": ("2026-08-28", "2027-08-17"),
    },
    {
        "id": "janmashtami",
        "name": "Janmashtami",
        "region": "Pan-India",
        "aliases": ("krishna-janmashtami",),
        "dates": ("2026-09-04", "2027-08-25"),
    },
    {
        "id": "durga-puja",
        "name": "Durga Puja",
        "region": "West Bengal",
        "aliases": ("durga-ashtami",),
        "dates": ("2026-10-19", "2027-10-07"),
    },
    {
        "id": "diwali",
        "name": "Diwali",
        "region": "Pan-India",
        "aliases": ("deepavali", "deepawali"),
        "dates": ("2026-11-08", "2027-10-29"),
    },
    {
        "id": "christmas",
        "name": "Christmas",
        "region": "Pan-India",
        "aliases": (),
        "dates": ("2026-12-25", "2027-12-25"),
    },
)

# GitHub usernames: alphanumeric or single hyphens, max 39 chars,
# never starting or ending with a hyphen.
_USERNAME_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?$")

# Activity keys that must be numbers when present (see CONTRACT.md).
_NUMERIC_ACTIVITY_KEYS = (
    "commits_7d",
    "contributions_7d",
    "merged_prs_7d",
    "open_prs",
    "failing_ci_repos",
    "hour_ist",
    "month",
)


class _InputError(Exception):
    """Bad usage or bad input data: exit 2."""


class _RuntimeFailure(Exception):
    """Fetch/compute/render/write failure: exit 1."""


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="living",
        description=(
            "Generate the Living README pixel-ocean panel from real "
            "GitHub activity (or a clearly simulated preset)."
        ),
    )
    subparsers = parser.add_subparsers(dest="command", metavar="command")
    generate = subparsers.add_parser(
        "generate",
        help="generate the SVG panel and its state.json readout",
        description=(
            "Generate the SVG panel and state.json. With no source "
            "flag, real activity is fetched (same as --fetch)."
        ),
    )
    generate.add_argument(
        "--out",
        default=DEFAULT_OUT,
        metavar="PATH",
        help=f"where to write the SVG panel (default: {DEFAULT_OUT})",
    )
    generate.add_argument(
        "--state-out",
        default=DEFAULT_STATE_OUT,
        metavar="PATH",
        help=f"where to write the state JSON (default: {DEFAULT_STATE_OUT})",
    )
    source = generate.add_mutually_exclusive_group()
    source.add_argument(
        "--data",
        metavar="SNAPSHOT.json",
        help="read activity from a JSON snapshot file instead of fetching",
    )
    source.add_argument(
        "--preset",
        choices=PRESET_NAMES,
        help="use a simulated preset activity (state.json gets simulated: true)",
    )
    source.add_argument(
        "--fetch",
        action="store_true",
        help="fetch real activity from GitHub (the default)",
    )
    generate.add_argument(
        "--username",
        default=DEFAULT_USERNAME,
        help=f"GitHub username the panel describes (default: {DEFAULT_USERNAME})",
    )
    generate.add_argument(
        "--season",
        choices=SEASONS,
        metavar="NAME",
        help=(
            "preview override: force this season in the generated state "
            "(winter|spring|summer|monsoon|autumn); activity is untouched"
        ),
    )
    generate.add_argument(
        "--festival",
        metavar="ID-OR-NAME",
        help=(
            "preview override: force this festival in the generated state "
            "(id or name, e.g. diwali, 'Eid al-Fitr'); also sets the "
            "season from the festival date unless --season is given"
        ),
    )
    generate.add_argument(
        "--date",
        metavar="YYYY-MM-DD",
        help=(
            "preview date (IST calendar date): its month sets the season "
            "and, within 2 days of a festival anchor, the festival; "
            "also sets metrics month. Use it to generate dated previews."
        ),
    )
    return parser


def _load_module(name: str) -> Any:
    """Import a sibling living.* module, or fail as a runtime error."""
    try:
        return importlib.import_module(f"living.{name}")
    except ImportError as exc:
        raise _RuntimeFailure(
            f"living.{name} is unavailable ({exc}); "
            "the state/render/fetch slices must be present to generate"
        ) from exc


def _validate_username(username: str) -> None:
    if not _USERNAME_RE.match(username or ""):
        raise _InputError(f"invalid GitHub username: {username!r}")


def _validate_activity(activity: Any, origin: str) -> dict:
    if not isinstance(activity, dict):
        raise _InputError(
            f"{origin} must be a JSON object of activity fields, "
            f"got {type(activity).__name__}"
        )
    for key in _NUMERIC_ACTIVITY_KEYS:
        if key in activity:
            value = activity[key]
            # bool is a subclass of int; True is not a commit count.
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise _InputError(
                    f"{origin}: {key!r} must be a number, got {value!r}"
                )
    if "username" in activity and not isinstance(activity["username"], str):
        raise _InputError(
            f"{origin}: 'username' must be a string, got {activity['username']!r}"
        )
    return activity


def _activity_from_data(path: str) -> dict:
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError as exc:
        raise _InputError(f"cannot read --data file {path!r}: {exc}") from exc
    try:
        activity = json.loads(text)
    except json.JSONDecodeError as exc:
        raise _InputError(f"--data file {path!r} is not valid JSON: {exc}") from exc
    return _validate_activity(activity, f"--data file {path!r}")


def _activity_from_preset(name: str) -> dict:
    state_module = _load_module("state")
    presets = getattr(state_module, "PRESETS", None)
    if not isinstance(presets, dict) or name not in presets:
        raise _RuntimeFailure(
            f"living.state.PRESETS does not define preset {name!r}"
        )
    preset = presets[name]
    if not isinstance(preset, dict):
        raise _RuntimeFailure(
            f"living.state.PRESETS[{name!r}] is not an activity dict"
        )
    # Copy so the shared preset is never mutated by username injection.
    return dict(preset)


def _activity_from_fetch(username: str) -> dict:
    fetch_module = _load_module("fetch")
    try:
        activity = fetch_module.fetch_activity(username)
    except Exception as exc:  # network/API errors: never fabricate data
        raise _RuntimeFailure(
            f"fetching real activity for {username} failed: {exc}"
        ) from exc
    if not isinstance(activity, dict):
        raise _RuntimeFailure(
            "living.fetch.fetch_activity did not return an activity dict"
        )
    return dict(activity)


def _season_for_month(month: int) -> str:
    """CLI preview season for a month (five seasons; see SEASONS)."""
    return _SEASON_BY_MONTH[month]


def _parse_date(text: str) -> datetime.date:
    """Parse a --date value as an IST calendar date, or fail (exit 2).

    The format is strict YYYY-MM-DD with zero padding: strptime alone
    would also accept "2026-11-8", which we reject so dated previews
    stay unambiguous in filenames and logs.
    """
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", text or ""):
        raise _InputError(
            f"invalid --date {text!r}: expected YYYY-MM-DD, e.g. 2026-11-08"
        )
    try:
        return datetime.datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError:
        raise _InputError(
            f"invalid --date {text!r}: expected a real YYYY-MM-DD date"
        ) from None


def _normalise_festival_token(text: str) -> str:
    """Lowercase and collapse separators so 'Eid al-Fitr' == 'eid-al-fitr'."""
    return re.sub(r"[\s_-]+", "-", (text or "").strip().lower()).strip("-")


def _resolve_festival(query: str) -> dict:
    """Resolve a --festival id, name or alias to its FESTIVALS entry."""
    wanted = _normalise_festival_token(query)
    for festival in FESTIVALS:
        candidates = [festival["id"], festival["name"], *festival["aliases"]]
        if any(_normalise_festival_token(c) == wanted for c in candidates):
            return festival
    known = ", ".join(f["id"] for f in FESTIVALS)
    raise _InputError(f"unknown festival {query!r} (known: {known})")


def _festival_anchors(festival: dict) -> list[datetime.date]:
    return [
        datetime.date.fromisoformat(text) for text in festival["dates"]
    ]


def _festival_anchor(
    festival: dict, near: Optional[datetime.date] = None
) -> datetime.date:
    """Anchor date for a festival: nearest to ``near``, else the first."""
    anchors = sorted(_festival_anchors(festival))
    if near is None:
        return anchors[0]
    return min(anchors, key=lambda anchor: abs((anchor - near).days))


def _festival_on_date(
    day: datetime.date,
) -> Optional[tuple[dict, datetime.date]]:
    """Festival whose anchor is within FESTIVAL_WINDOW_DAYS of ``day``.

    Windows can overlap (Onam 2026-08-26 and Raksha Bandhan 2026-08-28
    are two days apart), so the nearest anchor wins; an exact tie goes
    to the earlier anchor, then to table order.
    """
    best: Optional[tuple[int, datetime.date, int, dict, datetime.date]] = None
    for order, festival in enumerate(FESTIVALS):
        for anchor in _festival_anchors(festival):
            distance = abs((day - anchor).days)
            if distance > FESTIVAL_WINDOW_DAYS:
                continue
            key = (distance, anchor, order)
            if best is None or key < best[:3]:
                best = (*key, festival, anchor)
    if best is None:
        return None
    return best[3], best[4]


def _write_outputs(out_path: Path, svg: str, state_path: Path, state_text: str) -> None:
    """Write both outputs, staging via temp files in the target dirs.

    Both payloads are fully prepared before anything is written, and
    each file lands via os.replace, so a failure does not leave a
    truncated panel or state file behind.
    """
    staged: list[tuple[Path, Path]] = []  # (temp path, final path)
    try:
        for final_path, payload in ((out_path, svg), (state_path, state_text)):
            final_path.parent.mkdir(parents=True, exist_ok=True)
            fd, temp_name = tempfile.mkstemp(
                dir=str(final_path.parent),
                prefix=final_path.name + ".",
                suffix=".tmp",
            )
            temp_path = Path(temp_name)
            staged.append((temp_path, final_path))
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(payload)
        for temp_path, final_path in staged:
            os.replace(temp_path, final_path)
    except OSError as exc:
        for temp_path, _ in staged:
            try:
                temp_path.unlink(missing_ok=True)
            except OSError:
                pass
        raise _RuntimeFailure(f"cannot write output: {exc}") from exc


def _generate(args: argparse.Namespace) -> int:
    _validate_username(args.username)

    # Preview inputs are validated before any fetch, so a bad --date or
    # --festival fails fast (exit 2) without touching the network.
    preview_date = _parse_date(args.date) if args.date is not None else None
    festival_arg = (
        _resolve_festival(args.festival) if args.festival is not None else None
    )

    out_path = Path(args.out)
    state_path = Path(args.state_out)
    if out_path.resolve() == state_path.resolve():
        raise _InputError("--out and --state-out must be different files")

    if args.preset is not None:
        activity = _activity_from_preset(args.preset)
        simulated = True
    elif args.data is not None:
        activity = _activity_from_data(args.data)
        simulated = None  # respect the snapshot/compute_state, default False
    else:  # --fetch, or no source flag: real data
        activity = _activity_from_fetch(args.username)
        simulated = False

    activity.setdefault("username", args.username)
    if preview_date is not None:
        # The preview date is the date the panel pretends to show, so the
        # echoed metrics month follows it, not the preset/snapshot month.
        activity["month"] = preview_date.month

    state_module = _load_module("state")
    try:
        state = state_module.compute_state(activity)
    except Exception as exc:
        raise _RuntimeFailure(f"computing state failed: {exc}") from exc
    if not isinstance(state, dict):
        raise _RuntimeFailure("living.state.compute_state did not return a dict")
    state = dict(state)
    if simulated is None:
        state.setdefault("simulated", False)
    else:
        # Presets are always labelled simulated; fetched data never is,
        # whatever the upstream dict claimed.
        state["simulated"] = simulated

    # Preview overrides, applied after compute_state so they work whether
    # or not living.state knows about festivals or spring: state.py may
    # return four seasons and no festival key, and the CLI still previews
    # all five seasons and every festival in FESTIVALS. Precedence:
    # explicit --season beats the festival's season beats the --date
    # season; explicit --festival beats the --date festival. Overrides
    # change presentation only — never activity, never "simulated".
    date_festival = (
        _festival_on_date(preview_date) if preview_date is not None else None
    )
    festival = festival_arg or (date_festival[0] if date_festival else None)
    anchor: Optional[datetime.date] = None
    if festival is not None:
        # Nearest anchor to the preview date, else the first listed
        # anchor; a --festival outside its window still previews that
        # festival, anchored at its nearest date to the preview date.
        anchor = _festival_anchor(festival, near=preview_date)
    season: Optional[str] = None
    if args.season is not None:
        season = args.season
    elif festival is not None and anchor is not None:
        season = _season_for_month(anchor.month)
    elif preview_date is not None:
        season = _season_for_month(preview_date.month)
    if season is not None:
        state["season"] = season
    if festival is not None and anchor is not None:
        state["festival"] = {
            "id": festival["id"],
            "name": festival["name"],
            "region": festival["region"],
            "date": anchor.isoformat(),
        }

    render_module = _load_module("render")
    try:
        svg = render_module.render_svg(state)
    except Exception as exc:
        raise _RuntimeFailure(f"rendering SVG failed: {exc}") from exc
    if not isinstance(svg, str) or not svg.strip():
        raise _RuntimeFailure("living.render.render_svg did not return SVG text")
    if not svg.endswith("\n"):
        svg += "\n"

    try:
        state_text = json.dumps(state, indent=2, sort_keys=True) + "\n"
    except (TypeError, ValueError) as exc:
        raise _RuntimeFailure(f"state is not JSON-serializable: {exc}") from exc

    _write_outputs(out_path, svg, state_path, state_text)

    label = state.get("label", "unknown")
    kind = "simulated" if state["simulated"] else "real"
    overrides = []
    if season is not None:
        overrides.append(f"season {season}")
    if festival is not None:
        overrides.append(f"festival {festival['name']}")
    suffix = (
        f" [preview overrides: {', '.join(overrides)}]" if overrides else ""
    )
    print(
        f"wrote {out_path} and {state_path} "
        f"(state: {label}, {kind} activity for {args.username}){suffix}"
    )
    return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Run the CLI. Returns 0 ok, 2 usage/input error, 1 runtime failure."""
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        # argparse already printed help (0) or the usage error (2).
        return int(exc.code or 0)

    if args.command != "generate":
        parser.print_usage(sys.stderr)
        print("living: error: a command is required (try: generate)", file=sys.stderr)
        return 2

    try:
        return _generate(args)
    except _InputError as exc:
        print(f"living: error: {exc}", file=sys.stderr)
        return 2
    except _RuntimeFailure as exc:
        print(f"living: error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":  # pragma: no cover - exercised via python -m living
    raise SystemExit(main())
