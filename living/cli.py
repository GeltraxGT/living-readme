"""Command line interface for the Living README panel.

Usage (see CONTRACT.md):

    python -m living generate [--out assets/living.svg]
                              [--state-out assets/state.json]
                              [--data snapshot.json |
                               --preset calm|busy|storm|night |
                               --fetch]
                              [--username GeltraxGT]

With no source flag, ``generate`` fetches real activity (same as
``--fetch``). Exit codes: 0 success, 2 usage/input error,
1 runtime failure.

The sibling modules (``living.state``, ``living.render``,
``living.fetch``) are imported lazily inside the command so that
``--help`` and usage errors work even before they exist, and so tests
can substitute fakes via ``sys.modules``. This module never reads or
prints credentials; ``living.fetch`` owns token handling.
"""

from __future__ import annotations

import argparse
import importlib
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Any, Optional, Sequence

__all__ = ["main", "build_parser"]

PRESET_NAMES = ("calm", "busy", "storm", "night")
DEFAULT_USERNAME = "GeltraxGT"
DEFAULT_OUT = "assets/living.svg"
DEFAULT_STATE_OUT = "assets/state.json"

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
    "day_of_month",
    "day",
    "year",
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
    print(
        f"wrote {out_path} and {state_path} "
        f"(state: {label}, {kind} activity for {args.username})"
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
