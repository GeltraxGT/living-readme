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
- ``palette`` comes from ``hour_ist``: 5-8 dawn, 9-16 day, 17-19 dusk,
  anything else night.
- ``season`` is India-aware and deliberately uses four seasons, never
  ``spring``: 12-2 winter, 3-5 summer, 6-9 monsoon, 10-11 autumn.

All activity fields are optional and default to 0 (``username`` to ``""``).
Negative counts are clamped to 0; ``hour_ist`` wraps modulo 24 and
``month`` wraps modulo 12 (so the default month 0 reads as December /
winter rather than crashing).  ``simulated`` is propagated from the input
so presets stay labelled as simulated all the way into ``state.json``.
"""

from __future__ import annotations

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
    if 5 <= hour_ist <= 8:
        return "dawn"
    if 9 <= hour_ist <= 16:
        return "day"
    if 17 <= hour_ist <= 19:
        return "dusk"
    return "night"


def _season(month: int) -> str:
    # Four India seasons only; "spring" is intentionally never returned.
    if month in (12, 1, 2):
        return "winter"
    if month in (3, 4, 5):
        return "summer"
    if month in (6, 7, 8, 9):
        return "monsoon"
    return "autumn"  # 10, 11


def compute_state(activity: dict) -> dict:
    """Map an activity dict to a render-ready state dict. Pure."""
    if activity is None:
        activity = {}
    if not isinstance(activity, dict):
        raise ValueError(f"activity must be a dict, got {type(activity).__name__}")

    counts = {field: _count(activity, field) for field in _COUNT_FIELDS}
    hour_ist = _count(activity, "hour_ist") % 24
    # Month 0 (the default) wraps to December; 13 wraps to January, etc.
    month = ((_count(activity, "month") - 1) % 12) + 1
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
        "month": month,
        "username": username,
    }

    return {
        "label": label,
        "energy": round(energy, 4),
        "whale_speed": round(whale_speed, 2),
        "koi_count": koi_count,
        "koi_gather": round(koi_gather, 4),
        "bubble_density": round(bubble_density, 4),
        "palette": _palette(hour_ist),
        "season": _season(month),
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
