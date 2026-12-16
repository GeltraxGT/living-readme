"""Animated pixel-ocean SVG renderer for the Living README panel.

Slice B (issue #2). Binding rules live in ``CONTRACT.md``; in short:

- ``render_svg(state, width=900, height=450)`` returns a self-contained,
  animated SVG string: SMIL animation inside the SVG, no scripts and no
  external references (the ``xmlns`` namespace identifier is the only URL
  present, and it is never fetched).
- The whale and koi are original pixel art, hand-designed as bitmap maps
  below and rendered as ``<rect>`` pixels with horizontal runs of the same
  colour merged into single rects to keep the file size sane.
- Honest state mapping: whale crossing duration is ``whale_speed``
  seconds, the koi school has ``koi_count`` fish whose positions cluster
  as ``koi_gather`` rises, bubble/plankton counts come from
  ``bubble_density``, palette gradients follow ``palette``, ``season``
  drives its own particles and tint (winter snow, spring petals, summer
  sun rays, monsoon drizzle, autumn leaves), and rain is storm-only
  (``storm`` also forces a dark palette and a choppy surface). Monsoon
  drizzle is a separate, lighter particle class from storm rain and is
  never drawn during a storm; storm rain is never hidden by a festival.
- ``festival`` (a dict with ``id``/``name``/``region``/``colours``/
  ``particle``, or ``festival_name`` as a string fallback) shifts the
  scene accent to the festival colours and adds festival particles
  (diyas, fireworks, lanterns, petals, snow, confetti) on top of the
  season particles.
- Deterministic: identical state dicts produce byte-identical SVG. All
  pseudo-random placement is seeded from a hash of the normalised state;
  no clock or unseeded randomness is consulted.
- Accessible: ``<title>``/``<desc>`` describe the state label and key
  metrics, and simulated data is labelled as simulated.
- Robust: missing or partial state keys fall back to sensible defaults.

The scene is designed on a 900x450 canvas and scaled into the requested
``width``/``height`` viewBox.
"""

from __future__ import annotations

import hashlib
import json
import math
import random
import re
from xml.sax.saxutils import escape

__all__ = ["render_svg"]

# --------------------------------------------------------------------------
# Original pixel-art bitmaps (hand-designed for this panel).
# "." is transparent; every other character is a palette key.
# --------------------------------------------------------------------------

# Whale facing right: forked tail flukes on the left, blunt head on the
# right, pale belly, pectoral fin underneath. 42x16 pixels.
_WHALE_BITMAP = (
    "..DDDD....................................",
    ".DDDDDDD..................................",
    "..DDDDDDD.................................",
    "...DDDDDDBBBBBBBBBBBBBBBBBBBBBB...........",
    ".....DDDDDBBBBBBBBBBBBBBBBBBBBBBBBBBB.....",
    ".......DDDDBBBBBBBBBBBBBBBBBBBHHBBBBBBBB..",
    ".........BBBBBBBBBBBBBBBBBBBHBBBBBBBBBBBB.",
    "..........BBBBBBBBBBBBBBBBBBBBBBBBBBBWEBBB",
    "..........BBBBBBBBBBBBBBBBBBBBBBBBBBBBPBBB",
    ".........BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB.",
    "...DDDDDDDDLLLLLLLLLLLLLLLLLLLLLLLLLLLL...",
    "..DDDDDDDDBBBLLLLLLLLLLLLLLLLLLLLLLL......",
    ".DDDDDDDBBBBBBBBLLLLLLLLLLLLLLL...........",
    "..DDDD..............DDDDD.................",
    ".....................DDDDD................",
    "....................DDDD..................",
)

# Koi facing right: forked tail, patched body, dark eye. 18x9 pixels.
_KOI_BITMAP = (
    ".TT...............",
    ".TTT....OOO.......",
    "..TTOOOOOOOROOO...",
    "...OOWWOOOOOOOOO..",
    "...OOOOOOWWOOOEOO.",
    "...OOWWOOOOOOOOO..",
    "..TTOOOOOOOROOO...",
    ".TTT....OOO.......",
    ".TT...............",
)

# Koi colour variants, cycled through the school.
_KOI_VARIANTS = (
    {"O": "#f2762e", "T": "#f59a56", "W": "#fff4e0", "R": "#d64533", "E": "#1d2733"},
    {"O": "#e63946", "T": "#f28482", "W": "#ffffff", "R": "#8d0801", "E": "#1d2733"},
    {"O": "#f4b942", "T": "#ffd166", "W": "#fff8e7", "R": "#e07a2f", "E": "#1d2733"},
    {"O": "#f8f3e6", "T": "#e8dcc3", "W": "#f2762e", "R": "#d64533", "E": "#1d2733"},
)

# --------------------------------------------------------------------------
# Palettes. Each drives the sky/water gradients plus scene accents.
# "storm" is not a state palette; it overrides any palette when storming.
# --------------------------------------------------------------------------

_PALETTES = {
    "dawn": {
        "sky": ("#2e3a67", "#8a5a7d", "#f2a65a"),
        "water": ("#1d6f8a", "#0b2e4f"),
        "surface": "#ffd9a0",
        "orb": "#ffb26b",
        "orb_y": 118,
        "silhouette": "#24304f",
        "sand": "#8a6f4d",
        "whale": {"B": "#3a6ea5", "D": "#2b4f7c", "L": "#dceef7",
                  "H": "#7fb2d9", "W": "#ffffff", "E": "#12212f", "P": "#f2a0a0"},
        "stars": 24,
        "rays": 0.10,
    },
    "day": {
        "sky": ("#5fb6dd", "#a8dcf0", "#dff6ff"),
        "water": ("#1f8aa5", "#0a4d73"),
        "surface": "#ffffff",
        "orb": "#ffd93d",
        "orb_y": 62,
        "silhouette": "#3d7a8c",
        "sand": "#c2a878",
        "whale": {"B": "#3574a8", "D": "#26567f", "L": "#e8f4fa",
                  "H": "#8fc3e4", "W": "#ffffff", "E": "#12212f", "P": "#f2a0a0"},
        "stars": 0,
        "rays": 0.14,
    },
    "dusk": {
        "sky": ("#3b2f63", "#9c4a6e", "#e76f51"),
        "water": ("#17557a", "#081f3d"),
        "surface": "#ffb59a",
        "orb": "#ff8c5a",
        "orb_y": 120,
        "silhouette": "#2a2340",
        "sand": "#6e5a44",
        "whale": {"B": "#33597f", "D": "#24425f", "L": "#cfdde8",
                  "H": "#6d97b8", "W": "#ffffff", "E": "#0e1a26", "P": "#e08a8a"},
        "stars": 30,
        "rays": 0.07,
    },
    "night": {
        "sky": ("#050914", "#0d1b38", "#14264d"),
        "water": ("#0a3556", "#020d1f"),
        "surface": "#b9d4ea",
        "orb": "#f4f1de",
        "orb_y": 58,
        "silhouette": "#0a1428",
        "sand": "#3d3a33",
        "whale": {"B": "#2c4f73", "D": "#1f3a56", "L": "#b9cbda",
                  "H": "#5d84a6", "W": "#ffffff", "E": "#08121c", "P": "#c47a7a"},
        "stars": 72,
        "rays": 0.04,
    },
    "storm": {
        "sky": ("#0d1420", "#26313f", "#46586a"),
        "water": ("#12384f", "#04121f"),
        "surface": "#cbd5e1",
        "orb": "#8b98a5",
        "orb_y": 66,
        "silhouette": "#131c28",
        "sand": "#4a4238",
        "whale": {"B": "#2e4d6b", "D": "#213a52", "L": "#b4c6d4",
                  "H": "#5a7d9c", "W": "#ffffff", "E": "#08121c", "P": "#c47a7a"},
        "stars": 0,
        "rays": 0.0,
    },
}

# Season tints: a translucent overlay colour + opacity per season.
# Spring is accepted here even though living/state.py currently never
# returns it (Slice A is adding it); render stays defensive.
_SEASON_TINTS = {
    "winter": ("#bfe8ff", 0.12),
    "spring": ("#f6c6d8", 0.08),
    "summer": ("#ffe29a", 0.07),
    "monsoon": ("#57c7a3", 0.10),
    "autumn": ("#e8a04c", 0.10),
}

# Festival particle kinds. A festival dict may name one in "particle";
# anything unknown falls back to "confetti".
_FESTIVAL_PARTICLES = ("diyas", "fireworks", "lanterns", "petals", "snow", "confetti")
_FESTIVAL_DEFAULT_COLOURS = ("#ffd166", "#ef476f", "#06d6a0", "#118ab2")
_HEX_COLOUR = re.compile(r"^#[0-9a-fA-F]{6}$")

_LABELS = ("calm", "active", "busy", "storm")

# Design canvas; the whole scene is scaled into the requested viewBox.
_CANVAS_W = 900
_CANVAS_H = 450
_HORIZON = 155  # water surface line on the design canvas


# --------------------------------------------------------------------------
# Small helpers: coercion, formatting, bitmap rects.
# --------------------------------------------------------------------------

def _as_float(value, default):
    if isinstance(value, bool) or value is None:
        return default
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    if math.isnan(number) or math.isinf(number):
        return default
    return number


def _clamp(value, low, high):
    return max(low, min(high, value))


def _fmt(value):
    """Compact deterministic number formatting for SVG attributes."""
    text = f"{float(value):.2f}".rstrip("0").rstrip(".")
    return text if text not in ("-0", "") else "0"


def _bitmap_rects(bitmap, colours, pixel, css_class):
    """Render a bitmap map as rects, merging horizontal colour runs."""
    rects = []
    for row_index, row in enumerate(bitmap):
        col = 0
        while col < len(row):
            char = row[col]
            if char == "." or char not in colours:
                col += 1
                continue
            end = col
            while end + 1 < len(row) and row[end + 1] == char:
                end += 1
            rects.append(
                f'<rect class="{css_class}" x="{_fmt(col * pixel)}" '
                f'y="{_fmt(row_index * pixel)}" '
                f'width="{_fmt((end - col + 1) * pixel)}" '
                f'height="{_fmt(pixel)}" fill="{colours[char]}"/>'
            )
            col = end + 1
    return rects


def _normalise_festival(state):
    """Coerce ``festival``/``festival_name`` into a render-ready dict.

    Accepts ``state["festival"]`` as a dict with ``id``/``name``/``region``/
    ``colours``/``particle``, a bare string (treated as the name), or
    nothing — in which case ``state["festival_name"]`` (string) is the
    fallback. Returns ``None`` when no festival name is present, so a
    missing festival never renders festival particles. Invalid colours
    are dropped (defaults used when none survive); an unknown particle
    kind falls back to ``"confetti"``.
    """
    raw = state.get("festival")
    name = None
    festival_id = ""
    region = ""
    colours = None
    particle = None
    if isinstance(raw, dict):
        raw_name = raw.get("name")
        if isinstance(raw_name, str) and raw_name.strip():
            name = raw_name.strip()
        raw_id = raw.get("id")
        if isinstance(raw_id, str) and raw_id.strip():
            festival_id = raw_id.strip()
        raw_region = raw.get("region")
        if isinstance(raw_region, str) and raw_region.strip():
            region = raw_region.strip()
        raw_colours = raw.get("colours")
        if isinstance(raw_colours, (list, tuple)):
            colours = [
                colour.lower()
                for colour in raw_colours
                if isinstance(colour, str) and _HEX_COLOUR.match(colour.strip())
            ] or None
        raw_particle = raw.get("particle")
        if isinstance(raw_particle, str) and raw_particle.strip():
            particle = raw_particle.strip().lower()
    elif isinstance(raw, str) and raw.strip():
        name = raw.strip()
    if name is None:
        raw_name = state.get("festival_name")
        if isinstance(raw_name, str) and raw_name.strip():
            name = raw_name.strip()
    if name is None:
        return None
    if not festival_id:
        festival_id = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "festival"
    if particle not in _FESTIVAL_PARTICLES:
        particle = "confetti"
    return {
        "id": festival_id,
        "name": name,
        "region": region,
        "colours": tuple(colours) if colours else _FESTIVAL_DEFAULT_COLOURS,
        "particle": particle,
    }


def _normalise_state(state):
    """Coerce a possibly partial state dict into render-ready values."""
    if not isinstance(state, dict):
        state = {}
    storm = bool(state.get("storm", False))
    label = state.get("label")
    if label not in _LABELS:
        label = "storm" if storm else "calm"
    palette = state.get("palette")
    if palette not in _PALETTES or palette == "storm":
        palette = "day"
    season = state.get("season")
    if season not in _SEASON_TINTS:
        season = "summer"
    whale_speed = _as_float(state.get("whale_speed"), 32.0)
    if whale_speed <= 0:
        whale_speed = 32.0
    metrics = state.get("metrics")
    if not isinstance(metrics, dict):
        metrics = {}
    return {
        "label": label,
        "energy": _clamp(_as_float(state.get("energy"), 0.3), 0.0, 1.0),
        "whale_speed": _clamp(whale_speed, 4.0, 120.0),
        "koi_count": int(_clamp(_as_float(state.get("koi_count"), 3), 0, 16)),
        "koi_gather": _clamp(_as_float(state.get("koi_gather"), 0.35), 0.0, 1.0),
        "bubble_density": _clamp(
            _as_float(state.get("bubble_density"), 0.25), 0.0, 1.0
        ),
        "palette": palette,
        "season": season,
        "festival": _normalise_festival(state),
        "storm": storm,
        "metrics": metrics,
        "simulated": bool(state.get("simulated", False)),
    }


def _seeded_rng(state):
    """Deterministic RNG seeded from the normalised state values."""
    canonical = json.dumps(state, sort_keys=True, default=str)
    seed = int.from_bytes(hashlib.sha256(canonical.encode("utf-8")).digest()[:8], "big")
    return random.Random(seed)


# --------------------------------------------------------------------------
# Accessibility text.
# --------------------------------------------------------------------------

_METRIC_PHRASES = (
    ("commits_7d", "commits in the last 7 days"),
    ("contributions_7d", "contributions in the last 7 days"),
    ("merged_prs_7d", "merged pull requests in the last 7 days"),
    ("open_prs", "open pull requests"),
    ("failing_ci_repos", "public repos whose latest CI run failed"),
    ("hour_ist", "hour in India (IST)"),
    ("month", "month"),
)


def _title_and_desc(state):
    simulated = state["simulated"]
    title = f"Living README — {state['label']} pixel ocean"
    festival = state["festival"]
    if festival is not None:
        title += f" — {festival['name']}"
        if festival["region"]:
            title += f" ({festival['region']})"
    if simulated:
        title += " (simulated preview)"

    parts = [
        f"A pixel-art ocean panel in a {state['label']} state: "
        f"{state['palette']} palette, {state['season']} season."
    ]
    if festival is not None:
        festival_part = (
            f"Festival: {festival['name']}"
        )
        if festival["region"]:
            festival_part += f" ({festival['region']})"
        festival_part += (
            f" — {festival['particle']} in "
            + ", ".join(festival["colours"])
            + "."
        )
        parts.append(festival_part)
    if state["storm"]:
        parts.append(
            "Storm: dark sky, rain streaks and a choppy surface, "
            "because CI is failing."
        )
    parts.append(
        f"The whale crosses every {_fmt(state['whale_speed'])} seconds; "
        f"{state['koi_count']} koi swim below "
        f"(gather {_fmt(state['koi_gather'])}); "
        f"bubble density {_fmt(state['bubble_density'])}."
    )
    metrics = state["metrics"]
    phrases = [
        f"{metrics[key]} {phrase}"
        for key, phrase in _METRIC_PHRASES
        if key in metrics and metrics[key] is not None
    ]
    username = metrics.get("username")
    if isinstance(username, str) and username:
        phrases.append(f"for GitHub user {username}")
    if phrases:
        parts.append("Metrics: " + "; ".join(phrases) + ".")
    if simulated:
        parts.append("Simulated preview data — not real GitHub activity.")
    elif phrases:
        parts.append("Based on real GitHub activity.")
    else:
        parts.append("Activity metrics were not provided.")
    return title, " ".join(parts)


# --------------------------------------------------------------------------
# Scene pieces. All coordinates are on the 900x450 design canvas.
# --------------------------------------------------------------------------

def _sky_and_orb(palette, palette_name, rng):
    parts = [f'<rect x="0" y="0" width="{_CANVAS_W}" height="{_HORIZON + 2}" '
             f'fill="url(#skyGradient)"/>']
    # Stars (night/dusk/dawn only; the count comes from the palette).
    for _ in range(palette["stars"]):
        x = rng.uniform(8, _CANVAS_W - 8)
        y = rng.uniform(8, _HORIZON - 34)
        size = rng.choice((2, 2, 3))
        dur = rng.uniform(2.4, 5.0)
        begin = -rng.uniform(0, dur)
        parts.append(
            f'<rect class="star" x="{_fmt(x)}" y="{_fmt(y)}" width="{size}" '
            f'height="{size}" fill="#ffffff" opacity="0.8">'
            f'<animate attributeName="opacity" values="0.25;0.95;0.25" '
            f'dur="{_fmt(dur)}s" begin="{_fmt(begin)}s" repeatCount="indefinite"/>'
            f"</rect>"
        )
    # Sun or moon with a soft halo.
    orb_x = 748 if palette_name != "dawn" else 168
    orb_y = palette["orb_y"]
    parts.append(
        f'<circle class="orb-halo" cx="{orb_x}" cy="{orb_y}" r="46" '
        f'fill="{palette["orb"]}" opacity="0.18"/>'
        f'<circle class="orb" cx="{orb_x}" cy="{orb_y}" r="27" '
        f'fill="{palette["orb"]}"/>'
    )
    if palette_name == "night":
        # Crescent shadow so the orb reads as a moon.
        parts.append(
            f'<circle class="orb-shadow" cx="{orb_x + 13}" cy="{orb_y - 7}" '
            f'r="23" fill="{palette["sky"][1]}"/>'
        )
    # Pixel clouds drifting slowly across the sky.
    cloud_fill = "#ffffff" if palette_name == "day" else palette["sky"][2]
    for index in range(4):
        base_x = rng.uniform(-60, 760)
        base_y = rng.uniform(18, 96)
        scale = rng.uniform(0.8, 1.5)
        dur = rng.uniform(70, 110)
        begin = -rng.uniform(0, dur)
        blocks = "".join(
            f'<rect x="{bx}" y="{by}" width="{bw}" height="9" fill="{cloud_fill}"/>'
            for bx, by, bw in ((0, 9, 64), (10, 0, 40), (34, 4, 34))
        )
        parts.append(
            f'<g class="cloud" opacity="0.55">'
            f'<animateTransform attributeName="transform" type="translate" '
            f'values="{_fmt(base_x - 160)} {_fmt(base_y)};'
            f'{_fmt(base_x + 240)} {_fmt(base_y)}" dur="{_fmt(dur)}s" '
            f'begin="{_fmt(begin)}s" repeatCount="indefinite"/>'
            f'<g transform="scale({_fmt(scale)})">{blocks}</g></g>'
        )
    # Stepped pixel headlands on the horizon.
    silhouette = palette["silhouette"]
    for x, y, w, h in (
        (0, 138, 150, 19), (0, 126, 96, 14), (0, 116, 54, 12),
        (742, 140, 158, 17), (792, 128, 108, 14), (838, 118, 62, 12),
    ):
        parts.append(
            f'<rect class="headland" x="{x}" y="{y}" width="{w}" height="{h}" '
            f'fill="{silhouette}"/>'
        )
    return parts


def _water(palette, rng, energy):
    parts = [f'<rect x="0" y="{_HORIZON}" width="{_CANVAS_W}" '
             f'height="{_CANVAS_H - _HORIZON}" fill="url(#waterGradient)"/>']
    # Light rays slanting down from the surface (never in a storm).
    if palette["rays"] > 0:
        for index in range(5):
            x = 90 + index * 175 + rng.uniform(-24, 24)
            parts.append(
                f'<polygon class="ray" points="{_fmt(x)},{_HORIZON} '
                f'{_fmt(x + 42)},{_HORIZON} {_fmt(x + 96)},{_CANVAS_H} '
                f'{_fmt(x + 18)},{_CANVAS_H}" fill="#ffffff" '
                f'opacity="{_fmt(palette["rays"])}"/>'
            )
    # Sea floor, rocks and swaying pixel seaweed.
    parts.append(
        f'<rect class="seafloor" x="0" y="{_CANVAS_H - 26}" width="{_CANVAS_W}" '
        f'height="26" fill="{palette["sand"]}" opacity="0.55"/>'
    )
    for _ in range(7):
        x = rng.uniform(30, _CANVAS_W - 30)
        rx = rng.uniform(16, 40)
        parts.append(
            f'<ellipse class="rock" cx="{_fmt(x)}" cy="{_CANVAS_H - 14}" '
            f'rx="{_fmt(rx)}" ry="11" fill="{palette["silhouette"]}" opacity="0.7"/>'
        )
    for _ in range(9):
        x = rng.uniform(24, _CANVAS_W - 24)
        height = rng.uniform(38, 78)
        dur = rng.uniform(3.2, 5.2) / (0.7 + energy * 0.6)
        begin = -rng.uniform(0, dur)
        segments = []
        seg_h = height / 4
        for step in range(4):
            offset = (step % 2) * 5 - 2
            segments.append(
                f'<rect x="{_fmt(offset)}" y="{_fmt(-seg_h * (step + 1))}" '
                f'width="7" height="{_fmt(seg_h + 1)}" fill="#2e8b6e"/>'
            )
        parts.append(
            f'<g class="seaweed" transform="translate({_fmt(x)} {_CANVAS_H - 18})">'
            f'<g><animateTransform attributeName="transform" type="rotate" '
            f'values="-4 3 0;4 3 0;-4 3 0" dur="{_fmt(dur)}s" '
            f'begin="{_fmt(begin)}s" repeatCount="indefinite"/>'
            f'{"".join(segments)}</g></g>'
        )
    return parts


def _surface(palette, storm, energy):
    """Animated surface line; storm makes it choppy and faster."""
    if storm:
        step, amplitude, dur = 18, 9.0, 1.5
    else:
        step, amplitude, dur = 45, 2.5 + energy * 2.5, 4.5 - energy * 1.5

    def points(phase):
        coords = []
        x = 0
        index = 0
        while x <= _CANVAS_W:
            if storm:
                y = _HORIZON + (amplitude if (index + phase) % 2 else -amplitude)
            else:
                y = _HORIZON + amplitude * math.sin(
                    (x / _CANVAS_W) * math.pi * 6 + phase * math.pi
                )
            coords.append(f"{_fmt(x)},{_fmt(y)}")
            x += step
            index += 1
        return " ".join(coords)

    css = "surface storm" if storm else "surface"
    return [
        f'<polyline class="{css}" points="{points(0)}" fill="none" '
        f'stroke="{palette["surface"]}" stroke-width="3" '
        f'stroke-linejoin="round" opacity="0.9">'
        f'<animate attributeName="points" values="{points(0)};{points(1)};'
        f'{points(0)}" dur="{_fmt(dur)}s" repeatCount="indefinite"/></polyline>'
    ]


def _bubbles_and_plankton(state, rng):
    density = state["bubble_density"]
    energy = state["energy"]
    parts = []
    # Plankton motes: count derived from bubble_density.
    for _ in range(int(round(density * 40))):
        x = rng.uniform(12, _CANVAS_W - 12)
        y = rng.uniform(_HORIZON + 16, _CANVAS_H - 36)
        dur = rng.uniform(2.8, 6.0)
        begin = -rng.uniform(0, dur)
        parts.append(
            f'<rect class="plankton" x="{_fmt(x)}" y="{_fmt(y)}" width="3" '
            f'height="3" fill="#cdeffd" opacity="0.5">'
            f'<animate attributeName="opacity" values="0.15;0.75;0.15" '
            f'dur="{_fmt(dur)}s" begin="{_fmt(begin)}s" repeatCount="indefinite"/>'
            f"</rect>"
        )
    # Bubbles rising to the surface: count derived from bubble_density.
    bubble_count = int(round(4 + density * 56))
    for _ in range(bubble_count):
        x = rng.uniform(16, _CANVAS_W - 16)
        y = rng.uniform(_HORIZON + 60, _CANVAS_H - 34)
        radius = rng.uniform(2, 6)
        dur = rng.uniform(6.0, 13.0) / (0.6 + energy * 0.8)
        begin = -rng.uniform(0, dur)
        parts.append(
            f'<circle class="bubble" cx="{_fmt(x)}" cy="{_fmt(y)}" '
            f'r="{_fmt(radius)}" fill="#eaf7ff" fill-opacity="0.25" '
            f'stroke="#eaf7ff" stroke-opacity="0.65" stroke-width="1">'
            f'<animate attributeName="cy" values="{_fmt(y)};{_HORIZON + 7}" '
            f'dur="{_fmt(dur)}s" begin="{_fmt(begin)}s" repeatCount="indefinite"/>'
            f'<animate attributeName="opacity" values="0;0.95;0.95;0" '
            f'keyTimes="0;0.15;0.85;1" dur="{_fmt(dur)}s" '
            f'begin="{_fmt(begin)}s" repeatCount="indefinite"/></circle>'
        )
    return parts


def _whale(state, palette):
    pixel = 6
    whale_w = len(_WHALE_BITMAP[0]) * pixel
    speed = state["whale_speed"]
    # Negative begin: the whale is already mid-crossing on first paint,
    # never an empty panel waiting for it to swim in.
    begin = -speed * 0.38
    rects = "".join(_bitmap_rects(_WHALE_BITMAP, palette["whale"], pixel, "whale-pixel"))
    # Animated spout pixels above the head.
    spout = "".join(
        f'<rect class="spout" x="{sx}" y="{sy}" width="5" height="5" '
        f'fill="#dff3ff" opacity="0.85">'
        f'<animate attributeName="opacity" values="0.1;0.9;0.1" dur="2.6s" '
        f'begin="{_fmt(-0.4 * index)}s" repeatCount="indefinite"/></rect>'
        for index, (sx, sy) in enumerate(
            ((186, -22), (196, -32), (206, -22), (196, -14))
        )
    )
    bob_dur = 5.5 - state["energy"] * 2.0
    return [
        f'<g class="whale">'
        f'<animateTransform attributeName="transform" type="translate" '
        f'values="{_fmt(-whale_w - 30)} 178;{_fmt(_CANVAS_W + 30)} 178" '
        f'dur="{_fmt(speed)}s" begin="{_fmt(begin)}s" repeatCount="indefinite"/>'
        f'<g><animateTransform attributeName="transform" type="translate" '
        f'values="0 0;0 -9;0 0" dur="{_fmt(bob_dur)}s" '
        f'repeatCount="indefinite"/>'
        f"{spout}{rects}</g></g>"
    ]


def _koi_school(state, rng):
    count = state["koi_count"]
    gather = state["koi_gather"]
    pixel = 4
    koi_w = len(_KOI_BITMAP[0]) * pixel
    centre_x, centre_y = 450.0, 348.0
    parts = []
    for index in range(count):
        # Scattered home position, interpolated toward a school slot
        # around the centre as koi_gather rises.
        scatter_x = rng.uniform(50, _CANVAS_W - 130)
        scatter_y = rng.uniform(292, 398)
        slot_x = centre_x + ((index % 5) - 2) * 42 + rng.uniform(-8, 8)
        slot_y = centre_y + ((index // 5) - 0.5) * 40 + rng.uniform(-6, 6)
        x = _clamp(scatter_x * (1 - gather) + slot_x * gather, 16, _CANVAS_W - koi_w - 16)
        y = _clamp(scatter_y * (1 - gather) + slot_y * gather, 282, 402)
        flip = x > centre_x  # face back toward the middle of the panel
        colours = _KOI_VARIANTS[index % len(_KOI_VARIANTS)]
        rects = "".join(_bitmap_rects(_KOI_BITMAP, colours, pixel, "koi-pixel"))
        dur = (3.4 + (index % 4) * 0.7) / (0.7 + state["energy"] * 0.6)
        begin = -rng.uniform(0, dur)
        swim = 16 if not flip else -16
        inner_transform = (
            f' transform="translate({koi_w} 0) scale(-1 1)"' if flip else ""
        )
        parts.append(
            f'<g class="koi" transform="translate({_fmt(x)} {_fmt(y)})">'
            f'<g><animateTransform attributeName="transform" type="translate" '
            f'values="0 0;{swim} -5;0 0" dur="{_fmt(dur)}s" '
            f'begin="{_fmt(begin)}s" repeatCount="indefinite"/>'
            f'<g{inner_transform}>{rects}</g></g></g>'
        )
    return parts


def _rain(rng):
    """Storm-only rain streaks falling through the sky band."""
    parts = []
    for _ in range(80):
        x = rng.uniform(-10, _CANVAS_W + 30)
        y = rng.uniform(-165, -12)
        length = rng.uniform(14, 24)
        dur = rng.uniform(0.7, 1.1)
        begin = -rng.uniform(0, dur)
        parts.append(
            f'<line class="rain" x1="{_fmt(x)}" y1="{_fmt(y)}" '
            f'x2="{_fmt(x - 6)}" y2="{_fmt(y + length)}" stroke="#cfe8ff" '
            f'stroke-width="2" stroke-linecap="round" opacity="0.55">'
            f'<animateTransform attributeName="transform" type="translate" '
            f'values="0 0;-16 168" dur="{_fmt(dur)}s" begin="{_fmt(begin)}s" '
            f'repeatCount="indefinite"/></line>'
        )
    return parts


def _season_particles(state, palette, palette_name, rng):
    """Season particles in the sky band (0..horizon), seeded by ``rng``.

    Winter snowflakes, spring blossom petals, summer sun rays, monsoon
    drizzle, autumn leaves. Monsoon drizzle uses class ``drizzle`` —
    thinner, fewer and slower than storm ``rain`` — and is skipped
    entirely while storming, so storm rain stays the only rain then.
    Winter in a storm is a snowstorm, not a dusting: twice as many
    flakes, bigger (3-6px vs 2-3px), fully opaque and falling faster
    with a stronger sideways wind, so the snow reads through the 80
    rain streaks instead of being drowned by them. Rain and snow are
    drawn together in a storm — rain never hides the snow.
    """
    season = state["season"]
    storm = state["storm"]
    parts = []
    if season == "winter":
        if storm:
            count, sizes, opacity, dur_range, drift_range = (
                72, (3, 4, 5, 6), "1", (4.5, 8.0), (-48, 48)
            )
        else:
            count, sizes, opacity, dur_range, drift_range = (
                36, (2, 3, 3), "0.9", (7.0, 12.0), (-18, 18)
            )
        for _ in range(count):
            x = rng.uniform(4, _CANVAS_W - 4)
            y = rng.uniform(-14, -4)
            size = rng.choice(sizes)
            drift = rng.uniform(*drift_range)
            dur = rng.uniform(*dur_range)
            begin = -rng.uniform(0, dur)
            parts.append(
                f'<rect class="snowflake" x="{_fmt(x)}" y="{_fmt(y)}" '
                f'width="{size}" height="{size}" fill="#ffffff" opacity="{opacity}">'
                f'<animateTransform attributeName="transform" type="translate" '
                f'values="0 0;{_fmt(drift)} {_HORIZON + 22}" '
                f'dur="{_fmt(dur)}s" begin="{_fmt(begin)}s" '
                f'repeatCount="indefinite"/></rect>'
            )
    elif season == "spring":
        for _ in range(24):
            x = rng.uniform(4, _CANVAS_W - 4)
            y = rng.uniform(-14, -4)
            colour = rng.choice(("#f9a8c9", "#fbcfe8", "#ffffff", "#f472b6"))
            drift = rng.uniform(-46, -12)
            dur = rng.uniform(5.0, 9.0)
            begin = -rng.uniform(0, dur)
            parts.append(
                f'<rect class="petal" x="{_fmt(x)}" y="{_fmt(y)}" width="4" '
                f'height="3" fill="{colour}" opacity="0.9">'
                f'<animateTransform attributeName="transform" type="translate" '
                f'values="0 0;{_fmt(drift)} {_HORIZON + 12}" '
                f'dur="{_fmt(dur)}s" begin="{_fmt(begin)}s" '
                f'repeatCount="indefinite"/></rect>'
            )
    elif season == "summer":
        orb_x = 748 if palette_name != "dawn" else 168
        orb_y = palette["orb_y"]
        for index in range(8):
            angle = (index / 8) * 2 * math.pi
            x1 = orb_x + 34 * math.cos(angle)
            y1 = orb_y + 34 * math.sin(angle)
            x2 = orb_x + 58 * math.cos(angle)
            y2 = orb_y + 58 * math.sin(angle)
            dur = rng.uniform(2.6, 4.2)
            begin = -rng.uniform(0, dur)
            parts.append(
                f'<line class="sun-ray" x1="{_fmt(x1)}" y1="{_fmt(y1)}" '
                f'x2="{_fmt(x2)}" y2="{_fmt(y2)}" stroke="{palette["orb"]}" '
                f'stroke-width="3" stroke-linecap="round" opacity="0.7">'
                f'<animate attributeName="opacity" values="0.25;0.85;0.25" '
                f'dur="{_fmt(dur)}s" begin="{_fmt(begin)}s" '
                f'repeatCount="indefinite"/></line>'
            )
    elif season == "monsoon":
        if not storm:
            for _ in range(28):
                x = rng.uniform(-10, _CANVAS_W + 10)
                y = rng.uniform(-140, -12)
                length = rng.uniform(9, 15)
                dur = rng.uniform(1.0, 1.6)
                begin = -rng.uniform(0, dur)
                parts.append(
                    f'<line class="drizzle" x1="{_fmt(x)}" y1="{_fmt(y)}" '
                    f'x2="{_fmt(x - 3)}" y2="{_fmt(y + length)}" '
                    f'stroke="#bfe3ff" stroke-width="1" stroke-linecap="round" '
                    f'opacity="0.35">'
                    f'<animateTransform attributeName="transform" type="translate" '
                    f'values="0 0;-8 {_HORIZON + 16}" dur="{_fmt(dur)}s" '
                    f'begin="{_fmt(begin)}s" repeatCount="indefinite"/></line>'
                )
    elif season == "autumn":
        for _ in range(24):
            x = rng.uniform(4, _CANVAS_W - 4)
            y = rng.uniform(-14, -4)
            colour = rng.choice(("#e8a04c", "#d97706", "#c2410c", "#f5c04e"))
            drift = rng.uniform(-40, -8)
            dur = rng.uniform(5.0, 9.0)
            begin = -rng.uniform(0, dur)
            parts.append(
                f'<rect class="leaf" x="{_fmt(x)}" y="{_fmt(y)}" width="5" '
                f'height="4" fill="{colour}" opacity="0.95">'
                f'<animateTransform attributeName="transform" type="translate" '
                f'values="0 0;{_fmt(drift)} {_HORIZON + 12}" '
                f'dur="{_fmt(dur)}s" begin="{_fmt(begin)}s" '
                f'repeatCount="indefinite"/></rect>'
            )
    return parts


def _festival_particles(festival, rng):
    """Festival particles, drawn on top of (never instead of) the season.

    Kinds: ``diyas`` (warm glowing dots along the seafloor),
    ``fireworks`` (bursting star rects in the sky), ``lanterns``
    (floating warm rects rising through the sky), ``petals`` (coloured
    confetti dots), ``snow`` (white flakes) and ``confetti`` (coloured
    falling rects). A festival never hides a storm: storm rain and the
    choppy surface are rendered independently of this layer.
    """
    kind = festival["particle"]
    colours = festival["colours"]
    parts = []
    if kind == "diyas":
        for index in range(14):
            x = 30 + index * 60 + rng.uniform(-14, 14)
            y = _CANVAS_H - 30
            colour = rng.choice(colours)
            dur = rng.uniform(1.8, 3.4)
            begin = -rng.uniform(0, dur)
            parts.append(
                f'<g class="diya">'
                f'<rect x="{_fmt(x)}" y="{_fmt(y + 4)}" width="8" height="5" '
                f'fill="{colour}"/>'
                f'<circle cx="{_fmt(x + 4)}" cy="{_fmt(y)}" r="3" '
                f'fill="#ffd166" opacity="0.9">'
                f'<animate attributeName="opacity" values="0.4;1;0.4" '
                f'dur="{_fmt(dur)}s" begin="{_fmt(begin)}s" '
                f'repeatCount="indefinite"/></circle></g>'
            )
    elif kind == "fireworks":
        for _ in range(4):
            cx = rng.uniform(120, _CANVAS_W - 120)
            cy = rng.uniform(30, 110)
            colour = rng.choice(colours)
            for spark in range(8):
                angle = (spark / 8) * 2 * math.pi
                dx = 34 * math.cos(angle)
                dy = 34 * math.sin(angle)
                dur = rng.uniform(1.4, 2.0)
                begin = -rng.uniform(0, dur)
                parts.append(
                    f'<rect class="firework" x="{_fmt(cx)}" y="{_fmt(cy)}" '
                    f'width="3" height="3" fill="{colour}">'
                    f'<animateTransform attributeName="transform" type="translate" '
                    f'values="0 0;{_fmt(dx)} {_fmt(dy)}" dur="{_fmt(dur)}s" '
                    f'begin="{_fmt(begin)}s" repeatCount="indefinite"/>'
                    f'<animate attributeName="opacity" values="0;1;0" '
                    f'dur="{_fmt(dur)}s" begin="{_fmt(begin)}s" '
                    f'repeatCount="indefinite"/></rect>'
                )
    elif kind == "lanterns":
        for _ in range(10):
            x = rng.uniform(30, _CANVAS_W - 30)
            y = rng.uniform(70, 140)
            colour = rng.choice(colours)
            rise = rng.uniform(28, 55)
            dur = rng.uniform(6.0, 10.0)
            begin = -rng.uniform(0, dur)
            parts.append(
                f'<rect class="lantern" x="{_fmt(x)}" y="{_fmt(y)}" width="8" '
                f'height="12" fill="{colour}" opacity="0.9">'
                f'<animateTransform attributeName="transform" type="translate" '
                f'values="0 0;0 {_fmt(-rise)}" dur="{_fmt(dur)}s" '
                f'begin="{_fmt(begin)}s" repeatCount="indefinite"/>'
                f'<animate attributeName="opacity" values="0.55;1;0.55" '
                f'dur="{_fmt(dur)}s" begin="{_fmt(begin)}s" '
                f'repeatCount="indefinite"/></rect>'
            )
    elif kind == "petals":
        for _ in range(30):
            x = rng.uniform(4, _CANVAS_W - 4)
            y = rng.uniform(-14, -4)
            colour = rng.choice(colours)
            drift = rng.uniform(-46, -12)
            dur = rng.uniform(5.0, 9.0)
            begin = -rng.uniform(0, dur)
            parts.append(
                f'<rect class="festival-petal" x="{_fmt(x)}" y="{_fmt(y)}" '
                f'width="4" height="4" fill="{colour}" opacity="0.9">'
                f'<animateTransform attributeName="transform" type="translate" '
                f'values="0 0;{_fmt(drift)} {_HORIZON + 12}" '
                f'dur="{_fmt(dur)}s" begin="{_fmt(begin)}s" '
                f'repeatCount="indefinite"/></rect>'
            )
    elif kind == "snow":
        for _ in range(30):
            x = rng.uniform(4, _CANVAS_W - 4)
            y = rng.uniform(-14, -4)
            size = rng.choice((2, 3, 3))
            drift = rng.uniform(-18, 18)
            dur = rng.uniform(7.0, 12.0)
            begin = -rng.uniform(0, dur)
            parts.append(
                f'<rect class="festival-snow" x="{_fmt(x)}" y="{_fmt(y)}" '
                f'width="{size}" height="{size}" fill="#ffffff" opacity="0.9">'
                f'<animateTransform attributeName="transform" type="translate" '
                f'values="0 0;{_fmt(drift)} {_HORIZON + 22}" '
                f'dur="{_fmt(dur)}s" begin="{_fmt(begin)}s" '
                f'repeatCount="indefinite"/></rect>'
            )
    else:  # confetti
        for _ in range(36):
            x = rng.uniform(4, _CANVAS_W - 4)
            y = rng.uniform(-14, -4)
            colour = rng.choice(colours)
            drift = rng.uniform(-30, 30)
            dur = rng.uniform(4.0, 8.0)
            begin = -rng.uniform(0, dur)
            parts.append(
                f'<rect class="confetti" x="{_fmt(x)}" y="{_fmt(y)}" width="4" '
                f'height="3" fill="{colour}" opacity="0.95">'
                f'<animateTransform attributeName="transform" type="translate" '
                f'values="0 0;{_fmt(drift)} {_HORIZON + 12}" '
                f'dur="{_fmt(dur)}s" begin="{_fmt(begin)}s" '
                f'repeatCount="indefinite"/></rect>'
            )
    return parts


def _caption(state):
    username = state["metrics"].get("username")
    label = state["label"]
    text = f"{label} · {state['palette']} · {state['season']}"
    festival = state["festival"]
    if festival is not None:
        text += f" · {festival['name']}"
        if festival["region"]:
            text += f" ({festival['region']})"
    if isinstance(username, str) and username:
        text = f"{username} — {text}"
    if state["storm"]:
        text += " · CI failing"
    if state["simulated"]:
        text += " · simulated preview"
    if len(text) > 104:
        text = text[:101] + "…"
    pill_w = min(int(len(text) * 7.4) + 28, _CANVAS_W - 36)
    return [
        f'<g class="caption">'
        f'<rect x="18" y="{_CANVAS_H - 46}" width="{pill_w}" height="28" '
        f'rx="14" fill="#04121f" opacity="0.55"/>'
        f'<text x="32" y="{_CANVAS_H - 27}" fill="#ffffff" '
        f'font-family="ui-monospace, SFMono-Regular, Menlo, monospace" '
        f'font-size="13">{escape(text)}</text></g>'
    ]


# --------------------------------------------------------------------------
# Entry point.
# --------------------------------------------------------------------------

def render_svg(state, width=900, height=450):
    """Render the animated pixel-ocean SVG for a state dict.

    ``state`` follows the CONTRACT.md state shape; every key is optional.
    ``width``/``height`` set the SVG size and viewBox (the 900x450 scene
    is scaled to fit). Deterministic for identical state.
    """
    state = _normalise_state(state)
    width = int(_clamp(_as_float(width, 900), 60, 4000)) or 900
    height = int(_clamp(_as_float(height, 450), 60, 4000)) or 450

    palette_name = "storm" if state["storm"] else state["palette"]
    palette = _PALETTES[palette_name]
    rng = _seeded_rng(state)
    title, desc = _title_and_desc(state)
    tint_colour, tint_opacity = _SEASON_TINTS[state["season"]]

    sky_stops = "".join(
        f'<stop offset="{offset}" stop-color="{colour}"/>'
        for offset, colour in zip(("0", "0.55", "1"), palette["sky"])
    )
    water_stops = "".join(
        f'<stop offset="{offset}" stop-color="{colour}"/>'
        for offset, colour in zip(("0", "1"), palette["water"])
    )

    scene = []
    scene += _sky_and_orb(palette, palette_name, rng)
    scene += _water(palette, rng, state["energy"])
    scene += _bubbles_and_plankton(state, rng)
    scene += _koi_school(state, rng)
    scene += _whale(state, palette)
    scene += _surface(palette, state["storm"], state["energy"])
    scene += _season_particles(state, palette, palette_name, rng)
    if state["storm"]:
        scene += _rain(rng)
    # Season tint over the whole scene.
    scene.append(
        f'<rect class="season-tint" x="0" y="0" width="{_CANVAS_W}" '
        f'height="{_CANVAS_H}" fill="{tint_colour}" '
        f'opacity="{_fmt(tint_opacity)}"/>'
    )
    festival = state["festival"]
    if festival is not None:
        # Festival accent: a translucent wash in the first festival
        # colour plus the festival particles on top.
        scene.append(
            f'<rect class="festival-tint" x="0" y="0" width="{_CANVAS_W}" '
            f'height="{_CANVAS_H}" fill="{festival["colours"][0]}" '
            f'opacity="0.07"/>'
        )
        scene += _festival_particles(festival, rng)
    scene += _caption(state)

    scale_x = _fmt(width / _CANVAS_W)
    scale_y = _fmt(height / _CANVAS_H)
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" '
        f'height="{height}" viewBox="0 0 {width} {height}" role="img" '
        f'aria-labelledby="living-title living-desc">'
        f'<title id="living-title">{escape(title)}</title>'
        f'<desc id="living-desc">{escape(desc)}</desc>'
        f"<defs>"
        f'<linearGradient id="skyGradient" x1="0" y1="0" x2="0" y2="1">'
        f"{sky_stops}</linearGradient>"
        f'<linearGradient id="waterGradient" x1="0" y1="0" x2="0" y2="1">'
        f"{water_stops}</linearGradient>"
        f'<clipPath id="panelClip"><rect x="0" y="0" width="{_CANVAS_W}" '
        f'height="{_CANVAS_H}" rx="18"/></clipPath>'
        f"</defs>"
        f"<style>.whale-pixel,.koi-pixel,.star,.plankton,.headland,"
        f".cloud rect{{shape-rendering:crispEdges}}</style>"
        f'<g transform="scale({scale_x} {scale_y})">'
        f'<g clip-path="url(#panelClip)">{"".join(scene)}</g>'
        f'<rect x="1" y="1" width="{_CANVAS_W - 2}" height="{_CANVAS_H - 2}" '
        f'rx="17" fill="none" stroke="{palette["surface"]}" '
        f'stroke-opacity="0.35" stroke-width="2"/>'
        f"</g></svg>"
    )
    return svg
