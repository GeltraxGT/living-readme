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
- ``koi_count`` is a baseline school of 3 plus one koi per open PR,
  capped at 10, so open work is visible in the panel.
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
    koi_count = min(KOI_MAX_COUNT, KOI_BASE_COUNT + counts["open_prs"])
    bubble_density = _clamp01(
        counts["contributions_7d"] / BUBBLE_SATURATION_CONTRIBUTIONS
    )

    metrics = {
        "commits_7d": commits,
        "contributions_7d": counts["contributions_7d"],
        "merged_prs_7d": counts["merged_prs_7d"],
        "open_prs": counts["open_prs"],
        "failing_ci_repos": counts["failing_ci_repos"],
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
        "koi_gather": round(koi_gather, 4),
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
