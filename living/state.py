"""Pure activity -> ocean-state mapping for the Living README panel.

Binding rules live in ``CONTRACT.md``.  This module is deterministic and
side-effect free: the same activity dict always yields the same state dict,
and the input is never mutated.

Mapping summary (artistic, but fixed and documented here):

- ``energy`` comes from ``commits_7d``: 0 commits -> 0.15 floor, rising
  linearly and saturating at 1.0 around 60 commits in 7 days.
- ``label`` is ``calm`` (<10 commits), ``active`` (10-29) or ``busy``
  (30+); ``storm`` overrides every other label when
  ``failing_ci_repos > 0``.
- ``whale_speed`` is seconds per crossing (lower = faster): 48s at zero
  energy down to 14s at full energy, driven by energy alone so the storm
  flag stays an honest CI signal rather than a speed knob.
- ``koi_gather`` comes from ``merged_prs_7d``, saturating at 5 merges.
- ``koi_count`` / ``koi_school`` come from the live language mix
  (``language_mix``: name/colour/bytes/share, re-fetched from GitHub
  every generation — never hardcoded): the top languages each get
  koi — share >= 15% gets 3, >= 5% gets 2, otherwise 1 — capped at
  8 languages / 12 koi, each koi coloured with GitHub's language
  colour and sized by share (0.7x at a trace up to 1.6x for a
  dominant language). Without a language mix the school falls back
  to generic koi, 3 + 1 per open PR capped at 10, and the legend
  says so — the fallback is visible, never silent.
- ``turtle_count`` comes from ``public_repos``: 1 turtle per 30
  public repos, clamped 1..5 — turtles are the repo fleet, slow.
- ``eel_count`` comes from ``commits_7d``: 1 eel per 500 commits in
  7 days, clamped 1..4 — eels are recent commits, quick.
- ``plant_count`` comes from ``public_repos``: 1 seaweed stalk per
  20 public repos, clamped 3..9 — plants are repos rooted in the
  seabed (fallback 9 when the repo count is unknown).
- ``legend`` is a plain-language dict naming what each creature
  stands for, with the actual numbers behind it, so the demo page
  and README can show it without re-deriving anything.
- ``generated_at_utc`` / ``generated_at_ist`` are NOT computed here:
  the CLI stamps them at generation time (real wall-clock, never a
  preview --time/--date). ``staleness_minutes(state, now=None)``
  reads ``generated_at_utc`` and returns the age in minutes, or
  ``None`` when the stamp is missing/unparseable.
- ``bubble_density`` comes from ``contributions_7d``, saturating at 80.
- ``palette`` comes from ``hour_ist`` + ``minute_ist``: 5:00-8:59 dawn,
  9:00-16:59 day, 17:00-19:59 dusk, anything else night. ``time_of_day``
  is the same continuous phase name (kept separate from ``palette`` so
  the bucket label stays stable while the renderer interpolates
  smoothly inside it); ``time_ist`` is the ``"HH:MM"`` IST clock
  string and ``minute_ist`` the minute (0-59).
- ``season`` is India-aware with five real seasons: 12-2 winter,
  3-4 spring, 5-6 summer, 7-9 monsoon, 10-11 autumn.  (Spring used to
  be folded into summer; the contract was amended to make it real and
  narrow summer to May-Jun.)
- ``festival`` is the active festival entry from the fixed table in
  ``living/festivals.py`` (``living/festivals.json``) for the given
  year/month/day, or ``None``; ``festival_window`` is its +/-2-day
  active window, or ``None``.  A festival is looked up only when
  ``year`` and ``day_of_month`` (alias ``day``) are both supplied and
  valid — without them the state carries no festival, so old callers
  that pass month only are unaffected.  The festival overrides the
  season for rendering, but the state carries both: ``season`` is
  always the month's season regardless of any festival.

All activity fields are optional and default to 0 (``username`` to ``""``).
Negative counts are clamped to 0; ``hour_ist`` wraps modulo 24 and
``month`` wraps modulo 12 (so the default month 0 reads as December /
winter rather than crashing).  ``day_of_month`` (alias ``day``) and
``year`` are only used for the festival lookup: values outside 1..31
resp. any year the table does not cover simply mean "no festival".
``simulated`` is propagated from the input so presets stay labelled as
simulated all the way into ``state.json``.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone

from living.festivals import active_festival

# Commits in 7 days at which energy saturates (contract: "~60").
ENERGY_SATURATION_COMMITS = 60
ENERGY_FLOOR = 0.15
# Merged PRs in 7 days at which the koi are fully gathered.
KOI_GATHER_SATURATION_MERGES = 5
KOI_BASE_COUNT = 3
KOI_MAX_COUNT = 10
# Contributions in 7 days at which bubble density saturates.
BUBBLE_SATURATION_CONTRIBUTIONS = 80
# Whale crossing time in seconds at energy 0 and energy 1.
WHALE_SLOWEST_SECONDS = 48.0
WHALE_FASTEST_SECONDS = 14.0

# Label thresholds on commits_7d (storm overrides regardless).
ACTIVE_MIN_COMMITS = 10
BUSY_MIN_COMMITS = 30

# Koi school from the live language mix: top languages, each sized
# and counted by share. A language at >=15% gets 3 koi, >=5% gets 2,
# anything smaller gets 1; at most 8 languages and 12 koi total.
KOI_MAX_LANGUAGES = 8
KOI_MAX_TOTAL = 12
KOI_SHARE_THREE = 0.15
KOI_SHARE_TWO = 0.05
KOI_SCALE_MIN = 0.7
KOI_SCALE_MAX = 1.6
# Turtles: 1 per 30 public repos, 1..5. Eels: 1 per 500 commits in
# 7 days, 1..4. Plants: 1 seaweed stalk per 20 public repos, 3..9.
TURTLE_PER_REPOS = 30
TURTLE_MIN = 1
TURTLE_MAX = 5
EEL_PER_COMMITS = 500
EEL_MIN = 1
EEL_MAX = 4
PLANT_PER_REPOS = 20
PLANT_MIN = 3
PLANT_MAX = 9
PLANT_FALLBACK = 9
TURTLE_FALLBACK = 2

_GENERATED_AT_RE = re.compile(
    r"^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.\d+)?"
    r"(Z|[+-]\d{2}:?\d{2})?$"
)


def staleness_minutes(state, now=None) -> float | None:
    """Age of a generated state in minutes, or ``None`` if unknown.

    Reads ``state["generated_at_utc"]`` (ISO-8601, written by the CLI
    at generation time). Returns ``None`` when the stamp is missing
    or unparseable — a state without a stamp is of unknown age, and
    callers must say so rather than claim it is fresh. ``now`` is an
    injectable aware datetime (UTC) for tests; defaults to now.
    """
    if not isinstance(state, dict):
        return None
    stamp = state.get("generated_at_utc")
    if not isinstance(stamp, str) or not _GENERATED_AT_RE.match(stamp.strip()):
        return None
    try:
        generated = datetime.fromisoformat(stamp.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if generated.tzinfo is None:
        generated = generated.replace(tzinfo=timezone.utc)
    if now is None:
        now = datetime.now(timezone.utc)
    elif now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    return (now - generated).total_seconds() / 60.0


def _koi_scale(share: float) -> float:
    """Koi size multiplier from a language share (0..1)."""
    share = max(0.0, min(0.6, share))
    return round(KOI_SCALE_MIN + share * (KOI_SCALE_MAX - KOI_SCALE_MIN) / 0.6, 2)


def _koi_count_for_share(share: float) -> int:
    if share >= KOI_SHARE_THREE:
        return 3
    if share >= KOI_SHARE_TWO:
        return 2
    return 1


def _clean_language_mix(raw) -> list[dict]:
    """Normalise an activity ``language_mix`` into sorted entries.

    Each entry keeps ``language`` (str), ``color`` (``#rrggbb`` or
    ``None``), ``bytes`` (int >= 0) and ``share`` (0..1). Entries
    without a usable name are dropped; shares are re-derived from
    bytes when they do not sum to ~1 (a snapshot may carry stale
    shares), and the list is sorted by bytes descending. Returns []
    when nothing usable is present.
    """
    if not isinstance(raw, (list, tuple)):
        return []
    entries = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        name = item.get("language")
        if not isinstance(name, str) or not name.strip():
            continue
        raw_bytes = item.get("bytes", 0)
        if isinstance(raw_bytes, bool) or not isinstance(raw_bytes, (int, float)):
            continue
        colour = item.get("color")
        if not isinstance(colour, str) or not re.fullmatch(
            r"#[0-9a-fA-F]{6}", colour.strip()
        ):
            colour = None
        entries.append(
            {
                "language": name.strip(),
                "color": colour.lower() if colour else None,
                "bytes": max(0, int(raw_bytes)),
            }
        )
    entries.sort(key=lambda entry: -entry["bytes"])
    total = sum(entry["bytes"] for entry in entries)
    for entry in entries:
        entry["share"] = round(entry["bytes"] / total, 4) if total else 0.0
    return entries


def _koi_school(language_mix: list[dict], open_prs: int) -> tuple[list[dict], bool]:
    """Build the koi school from a cleaned language mix.

    Returns (school, from_languages): each school entry is
    ``{"language", "color", "share", "scale"}`` — one entry per koi,
    so a dominant language appears several times. With no usable
    language mix the school is generic (``language``/``color`` None)
    with the old baseline+open-PRs count, and ``from_languages`` is
    False so the legend can say so honestly.
    """
    if not language_mix:
        count = min(KOI_MAX_COUNT, KOI_BASE_COUNT + open_prs)
        school = [
            {"language": None, "color": None, "share": None, "scale": 1.0}
            for _ in range(count)
        ]
        return school, False
    school = []
    for entry in language_mix[:KOI_MAX_LANGUAGES]:
        for _ in range(_koi_count_for_share(entry["share"])):
            if len(school) >= KOI_MAX_TOTAL:
                break
            school.append(
                {
                    "language": entry["language"],
                    "color": entry["color"],
                    "share": entry["share"],
                    "scale": _koi_scale(entry["share"]),
                }
            )
        if len(school) >= KOI_MAX_TOTAL:
            break
    if not school:  # every share was 0 (empty account): one generic koi
        school = [{"language": None, "color": None, "share": None, "scale": 1.0}]
    return school, True

_COUNT_FIELDS = (
    "commits_7d",
    "contributions_7d",
    "merged_prs_7d",
    "open_prs",
    "failing_ci_repos",
)


def _clamp01(value: float) -> float:
    return max(0.0, min(1.0, value))


def _count(activity: dict, field: str) -> int:
    """Read a non-negative integer count, defaulting to 0."""
    raw = activity.get(field, 0)
    if raw is None:
        return 0
    # bool is an int subclass; True/False are not counts.
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        raise ValueError(f"{field} must be a number, got {type(raw).__name__}")
    return max(0, int(raw))


def _palette(hour_ist: int) -> str:
    return _time_of_day(hour_ist, 0)


def _time_of_day(hour_ist: int, minute_ist: int) -> str:
    """Continuous phase name from IST hour + minute.

    Boundaries are minute-exact: dawn 05:00-08:59, day 09:00-16:59,
    dusk 17:00-19:59, night otherwise. The renderer interpolates the
    sky smoothly inside a phase (and across its edges); this name is
    the coarse label the caption and state.json carry.
    """
    total = (hour_ist % 24) * 60 + (minute_ist % 60)
    if 300 <= total < 540:
        return "dawn"
    if 540 <= total < 1020:
        return "day"
    if 1020 <= total < 1200:
        return "dusk"
    return "night"


def _season(month: int) -> str:
    # Five India seasons; spring is real (Mar-Apr), summer is May-Jun.
    if month in (12, 1, 2):
        return "winter"
    if month in (3, 4):
        return "spring"
    if month in (5, 6):
        return "summer"
    if month in (7, 8, 9):
        return "monsoon"
    return "autumn"  # 10, 11


def _day_of_month(activity: dict) -> int:
    """Day of month for the festival lookup (``day_of_month``, alias ``day``).

    0 means "not supplied / not usable": out-of-range values (0, 32+)
    are treated as absent rather than crashing the lookup.
    """
    raw = activity.get("day_of_month", activity.get("day", 0))
    if raw is None:
        return 0
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        raise ValueError(f"day_of_month must be a number, got {type(raw).__name__}")
    day = int(raw)
    return day if 1 <= day <= 31 else 0


def compute_state(activity: dict) -> dict:
    """Map an activity dict to a render-ready state dict. Pure."""
    if activity is None:
        activity = {}
    if not isinstance(activity, dict):
        raise ValueError(f"activity must be a dict, got {type(activity).__name__}")

    counts = {field: _count(activity, field) for field in _COUNT_FIELDS}
    hour_ist = _count(activity, "hour_ist") % 24
    minute_ist = _count(activity, "minute_ist") % 60
    time_of_day = _time_of_day(hour_ist, minute_ist)
    # Month 0 (the default) wraps to December; 13 wraps to January, etc.
    month = ((_count(activity, "month") - 1) % 12) + 1
    day_of_month = _day_of_month(activity)
    year = _count(activity, "year")
    username = activity.get("username") or ""
    if not isinstance(username, str):
        username = str(username)

    commits = counts["commits_7d"]
    energy = ENERGY_FLOOR + (1.0 - ENERGY_FLOOR) * _clamp01(
        commits / ENERGY_SATURATION_COMMITS
    )
    storm = counts["failing_ci_repos"] > 0
    if storm:
        label = "storm"
    elif commits >= BUSY_MIN_COMMITS:
        label = "busy"
    elif commits >= ACTIVE_MIN_COMMITS:
        label = "active"
    else:
        label = "calm"

    whale_speed = WHALE_SLOWEST_SECONDS - (
        WHALE_SLOWEST_SECONDS - WHALE_FASTEST_SECONDS
    ) * energy
    koi_gather = _clamp01(
        counts["merged_prs_7d"] / KOI_GATHER_SATURATION_MERGES
    )
    language_mix = _clean_language_mix(activity.get("language_mix"))
    koi_school, koi_from_languages = _koi_school(
        language_mix, counts["open_prs"]
    )
    koi_count = len(koi_school)
    public_repos = _count(activity, "public_repos")
    turtle_count = (
        min(TURTLE_MAX, max(TURTLE_MIN, public_repos // TURTLE_PER_REPOS))
        if public_repos > 0
        else TURTLE_FALLBACK
    )
    eel_count = min(
        EEL_MAX, max(EEL_MIN, commits // EEL_PER_COMMITS)
    )
    plant_count = (
        min(PLANT_MAX, max(PLANT_MIN, public_repos // PLANT_PER_REPOS))
        if public_repos > 0
        else PLANT_FALLBACK
    )
    bubble_density = _clamp01(
        counts["contributions_7d"] / BUBBLE_SATURATION_CONTRIBUTIONS
    )

    # Plain-language legend, with the actual numbers, so the demo
    # page and README can show what each creature stands for without
    # re-deriving anything.
    if koi_from_languages:
        koi_summary = ", ".join(
            f"{entry['language']} {entry['share'] * 100:.1f}%"
            for entry in language_mix[:KOI_MAX_LANGUAGES]
            if entry["share"] > 0
        ) or "no language bytes yet"
        koi_legend = (
            f"Koi are the top languages by code bytes ({koi_summary}); "
            f"a koi wears its language's GitHub colour and its size "
            f"grows with its share — {koi_count} koi in the water."
        )
    else:
        koi_legend = (
            "Koi are the top languages by code bytes, but no language "
            f"mix was supplied, so {koi_count} generic koi swim instead "
            f"(baseline 3 + 1 per open PR)."
        )
    legend = {
        "whale": (
            f"Whale speed is total activity: {commits} commits in 7 days "
            f"→ crossing in {whale_speed:.0f}s (48s at zero energy, 14s "
            f"at full energy)."
        ),
        "koi": koi_legend,
        "turtles": (
            f"Turtles are the repo fleet: {turtle_count} slow turtles, "
            f"1 per 30 public repos ({public_repos} public repos)."
            if public_repos > 0
            else f"Turtles are the repo fleet: {turtle_count} slow turtles "
            "(public repo count unknown, so the fallback school swims)."
        ),
        "eels": (
            f"Eels are recent commits: {eel_count} quick eels, 1 per 500 "
            f"commits in 7 days ({commits} commits)."
        ),
        "plants": (
            f"Seaweed is repos rooted in the seabed: {plant_count} stalks, "
            f"1 per 20 public repos ({public_repos} public repos)."
            if public_repos > 0
            else f"Seaweed is repos rooted in the seabed: {plant_count} "
            "stalks (public repo count unknown, so the fallback bed grows)."
        ),
        "clock": (
            "Clock is real IST time: the sky, sun and moon follow the "
            "hour and minute. The panel is a snapshot — regenerated "
            "every 15 minutes — while the demo page's clock ticks live "
            "every second."
        ),
    }

    metrics = {
        "commits_7d": commits,
        "contributions_7d": counts["contributions_7d"],
        "merged_prs_7d": counts["merged_prs_7d"],
        "open_prs": counts["open_prs"],
        "failing_ci_repos": counts["failing_ci_repos"],
        "public_repos": public_repos,
        "hour_ist": hour_ist,
        "minute_ist": minute_ist,
        "month": month,
        "day_of_month": day_of_month,
        "year": year,
        "username": username,
    }

    # Festival lookup needs a real date; without year/day there is none.
    # The season is always the month's season — a festival overrides it
    # for rendering, but the state carries both.
    if day_of_month and year:
        festival, festival_window = active_festival(year, month, day_of_month)
    else:
        festival, festival_window = None, None

    return {
        "label": label,
        "energy": round(energy, 4),
        "whale_speed": round(whale_speed, 2),
        "koi_count": koi_count,
        "koi_school": koi_school,
        "koi_gather": round(koi_gather, 4),
        "turtle_count": turtle_count,
        "eel_count": eel_count,
        "plant_count": plant_count,
        "language_mix": language_mix[:10],
        "legend": legend,
        "bubble_density": round(bubble_density, 4),
        "palette": _palette(hour_ist),
        "time_of_day": time_of_day,
        "time_ist": f"{hour_ist:02d}:{minute_ist:02d}",
        "minute_ist": minute_ist,
        "season": _season(month),
        "festival": festival,
        "festival_window": festival_window,
        "storm": storm,
        "metrics": metrics,
        "simulated": bool(activity.get("simulated", False)),
    }


# Clearly simulated preview inputs (contract: PRESETS calm/busy/storm/night).
# Each is an activity dict; compute_state(PRESETS[name])["simulated"] is True.
PRESETS: dict[str, dict] = {
    "calm": {
        "commits_7d": 3,
        "contributions_7d": 6,
        "merged_prs_7d": 0,
        "open_prs": 1,
        "failing_ci_repos": 0,
        "hour_ist": 10,
        "month": 1,
        "username": "GeltraxGT",
        "simulated": True,
    },
    "busy": {
        "commits_7d": 48,
        "contributions_7d": 72,
        "merged_prs_7d": 6,
        "open_prs": 4,
        "failing_ci_repos": 0,
        "hour_ist": 14,
        "month": 7,
        "username": "GeltraxGT",
        "simulated": True,
    },
    "storm": {
        "commits_7d": 22,
        "contributions_7d": 35,
        "merged_prs_7d": 2,
        "open_prs": 3,
        "failing_ci_repos": 2,
        "hour_ist": 18,
        "month": 7,
        "username": "GeltraxGT",
        "simulated": True,
    },
    "night": {
        "commits_7d": 6,
        "contributions_7d": 9,
        "merged_prs_7d": 1,
        "open_prs": 2,
        "failing_ci_repos": 0,
        "hour_ist": 23,
        "month": 12,
        "username": "GeltraxGT",
        "simulated": True,
    },
}
