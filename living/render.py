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
  seconds, each koi swims the whole panel on its own path in its
  language's GitHub colour, sized by that language's share of code
  bytes (``koi_gather`` tightens the depth band they swim in),
  turtles glide near the seafloor (1 per 30 public repos), eels
  slither mid-water (1 per 500 commits in 7 days), seaweed
  stalks are rooted repos (1 per 20 public repos), and
  bubble/plankton counts come from ``bubble_density``; the sky is
  **continuous time-of-day**: the
  sky/water gradients interpolate smoothly between dawn/day/dusk/night
  keyframes by IST hour + minute (``metrics.hour_ist`` /
  ``metrics.minute_ist``, or top-level ``minute_ist``/``time_ist``),
  the sun arcs 06:00-18:00 and the moon arcs at night, stars fade in
  after dark, and the caption shows the clock (``"19:39 IST · dusk"``).
  A storm keeps its rain and choppy surface but **never hides the
  clock**: it only darkens the time-of-day sky, so storm-day is
  visibly brighter than storm-night and the orb still follows the arc.
- ``season`` drives the base sky/water colours (blended toward a
  season hue), a stronger tint, its own particles, and the creatures'
  animation tempo (winter sluggish, summer quick) — so a season reads
  even in a storm, where the tint is boosted further. Season particles:
  winter snow, spring petals, summer sun rays, monsoon drizzle,
  autumn leaves; rain is storm-only (``storm`` also forces a choppy
  surface). Monsoon drizzle is a separate, lighter particle class
  from storm rain and is never drawn during a storm; storm rain is
  never hidden by a festival.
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

# Turtle facing right: domed shell, head, flippers. 24x9 pixels.
_TURTLE_BITMAP = (
    ".......SSSSSS...........",
    ".....SSSSSSSSSS.........",
    "....SSSSSSSSSSSS........",
    "...SSSSSSSSSSSSSSHEH....",
    "...SSSSSSSSSSSSSSHHHHH..",
    "....SSSSSSSSSSSS........",
    ".....FFFF....FFFF.......",
    "....FFFF......FFFF......",
    "...FFF..........FFF.....",
)
_TURTLE_COLOURS = {
    "S": "#3a7d5c",
    "H": "#8fb573",
    "E": "#12212f",
    "F": "#2c6b4e",
}

# Koi colour variants, cycled through the school when a koi has no
# language colour (generic fallback school only).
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
}

# A brighter midday variant, used only as a 12:00 keyframe so the
# interpolation peaks at noon instead of plateauing from 09:00-16:00.
_DAY_BRIGHT = {
    "sky": ("#6fc3e8", "#b8e4f5", "#eaf9ff"),
    "water": ("#22a0bd", "#0a5a86"),
    "surface": "#ffffff",
    "orb": "#ffe14d",
    "orb_y": 62,
    "silhouette": "#3d7a8c",
    "sand": "#c2a878",
    "whale": {"B": "#3574a8", "D": "#26567f", "L": "#e8f4fa",
              "H": "#8fc3e4", "W": "#ffffff", "E": "#12212f", "P": "#f2a0a0"},
    "stars": 0,
    "rays": 0.16,
}

# Continuous time-of-day keyframes: (minute of IST day, palette).
# The sky interpolates linearly between neighbours, so 07:30 is
# visibly between dawn and day and 18:30 between dusk and night —
# never a hard bucket switch at 09:00 or 17:00. Night wraps midnight.
_TIME_KEYFRAMES = (
    (0, _PALETTES["night"]),
    (300, _PALETTES["night"]),    # 05:00, still night
    (360, _PALETTES["dawn"]),     # 06:00, dawn
    (540, _PALETTES["day"]),      # 09:00, day
    (720, _DAY_BRIGHT),           # 12:00, brightest day
    (960, _PALETTES["day"]),      # 16:00, day
    (1020, _PALETTES["dusk"]),    # 17:00, dusk
    (1110, _PALETTES["dusk"]),    # 18:30, dusk peak
    (1200, _PALETTES["night"]),   # 20:00, night
    (1440, _PALETTES["night"]),   # 24:00, night
)

# Season sky/water shift: each season blends the base sky and water
# toward its hue, so the season is visible in the gradients themselves
# — not only in the tint overlay or the particles. Stronger in a
# storm, where the tint alone used to be drowned by the dark palette.
_SEASON_SKY_SHIFT = {
    "winter": ("#7fb8e8", 0.30, 0.42),   # cold blue
    "spring": ("#f2b8d0", 0.30, 0.42),   # pink-green
    "summer": ("#ffe9a8", 0.30, 0.42),   # bright warm
    "monsoon": ("#6fae9a", 0.30, 0.42),  # grey-green
    "autumn": ("#e8a04c", 0.30, 0.42),   # amber
}

# Season animation tempo (artistic only — never touches whale_speed,
# koi_count or koi_gather, which stay honest activity mappings):
# winter creatures move sluggishly, summer quickest.
_SEASON_SWIM = {
    "winter": 0.85,
    "spring": 1.10,
    "summer": 1.15,
    "monsoon": 0.90,
    "autumn": 1.0,
}

# Storm darkening: a storm darkens the time-of-day sky instead of
# replacing it, so storm-day stays visibly brighter than storm-night.
_STORM_DARKEN = 0.62
_STORM_GREY_BLEND = 0.25
_STORM_GREY = "#46586a"

# Season tints: a translucent overlay colour + opacity per season.
# Spring is accepted here even though living/state.py currently never
# returns it (Slice A is adding it); render stays defensive.
# Opacities are deliberately strong (0.15-0.20, boosted x1.5 in a
# storm) so the season reads through rain and dark skies — the old
# 0.07-0.12 tints were overwhelmed by the storm palette.
_SEASON_TINTS = {
    "winter": ("#bfe8ff", 0.20),
    "spring": ("#f6c6d8", 0.17),
    "summer": ("#ffe29a", 0.15),
    "monsoon": ("#57c7a3", 0.20),
    "autumn": ("#e8a04c", 0.20),
}
_SEASON_TINT_STORM_BOOST = 1.5
_SEASON_TINT_MAX_OPACITY = 0.32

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


def _hex_to_rgb(colour):
    colour = colour.lstrip("#")
    return tuple(int(colour[i:i + 2], 16) for i in (0, 2, 4))


def _rgb_to_hex(rgb):
    return "#{:02x}{:02x}{:02x}".format(
        *(max(0, min(255, int(round(channel)))) for channel in rgb)
    )


def _lerp_colour(a, b, t):
    """Linear interpolation between two #rrggbb colours."""
    ra, ga, ba = _hex_to_rgb(a)
    rb, gb, bb = _hex_to_rgb(b)
    return _rgb_to_hex((
        ra + (rb - ra) * t,
        ga + (gb - ga) * t,
        ba + (bb - ba) * t,
    ))


def _lighten_colour(colour, factor):
    """Move a colour toward white by ``factor`` (0..1)."""
    r, g, b = _hex_to_rgb(colour)
    return _rgb_to_hex((
        r + (255 - r) * factor,
        g + (255 - g) * factor,
        b + (255 - b) * factor,
    ))


def _koi_colours(entry, fallback_index):
    """Palette for one koi: its language's GitHub colour if it has
    one (body + patch in that colour, tail a lighter tint of it),
    else one of the generic variants."""
    colour = entry.get("color") if isinstance(entry, dict) else None
    if isinstance(colour, str) and _HEX_COLOUR.match(colour.strip()):
        base = colour.strip().lower()
        return {
            "O": base,
            "T": _lighten_colour(base, 0.45),
            "W": "#fff4e0",
            "R": _darken_colour(base, 0.75),
            "E": "#1d2733",
        }
    return _KOI_VARIANTS[fallback_index % len(_KOI_VARIANTS)]


def _darken_colour(colour, factor):
    """Multiply a colour toward black by ``factor`` (0..1)."""
    r, g, b = _hex_to_rgb(colour)
    return _rgb_to_hex((r * factor, g * factor, b * factor))


def _lerp_palette(a, b, t):
    """Interpolate two palette dicts (colours, stars, rays)."""
    return {
        "sky": tuple(_lerp_colour(x, y, t) for x, y in zip(a["sky"], b["sky"])),
        "water": tuple(_lerp_colour(x, y, t) for x, y in zip(a["water"], b["water"])),
        "surface": _lerp_colour(a["surface"], b["surface"], t),
        "orb": _lerp_colour(a["orb"], b["orb"], t),
        "silhouette": _lerp_colour(a["silhouette"], b["silhouette"], t),
        "sand": _lerp_colour(a["sand"], b["sand"], t),
        "whale": {
            key: _lerp_colour(a["whale"][key], b["whale"][key], t)
            for key in a["whale"]
        },
        "stars": int(round(a["stars"] + (b["stars"] - a["stars"]) * t)),
        "rays": a["rays"] + (b["rays"] - a["rays"]) * t,
    }


def _time_of_day_for(total_minutes):
    """Phase name for a minute-of-day (same boundaries as living.state)."""
    if 300 <= total_minutes < 540:
        return "dawn"
    if 540 <= total_minutes < 1020:
        return "day"
    if 1020 <= total_minutes < 1200:
        return "dusk"
    return "night"


def _orb_position(total_minutes):
    """Sun/moon arc position: sun 06:00-18:00, moon at night.

    Both rise in the east (left), peak near the top at mid-arc and
    set in the west (right). Returns (x, y, is_moon).
    """
    if 360 <= total_minutes <= 1080:
        # 06:00-18:00 inclusive: the sun is still on the horizon at
        # 18:00 itself; the moon takes over from 18:01.
        progress = (total_minutes - 360) / 720.0
        is_moon = False
    elif total_minutes >= 1080:
        progress = (total_minutes - 1080) / 720.0
        is_moon = True
    else:  # 00:00-06:00: second half of the night arc
        progress = (total_minutes + 360) / 720.0
        is_moon = True
    x = 130 + 640 * progress
    y = 132 - 96 * math.sin(math.pi * progress)
    return x, y, is_moon


def _scene_palette(hour_ist, minute_ist, season, storm):
    """Full scene colours for an IST clock time, season and storm flag.

    Interpolates the time-of-day keyframes, blends the season hue
    into sky/water, then — only if storming — darkens the result
    instead of replacing it, so storm-day and storm-night differ and
    the orb still follows the clock.
    """
    total = (hour_ist % 24) * 60 + (minute_ist % 60)
    before = _TIME_KEYFRAMES[0][1]
    after = _TIME_KEYFRAMES[-1][1]
    span = 1.0
    for index in range(len(_TIME_KEYFRAMES) - 1):
        start_minute, start_palette = _TIME_KEYFRAMES[index]
        end_minute, end_palette = _TIME_KEYFRAMES[index + 1]
        if start_minute <= total < end_minute:
            before, after = start_palette, end_palette
            span = (total - start_minute) / (end_minute - start_minute)
            break
    else:
        before = after = _TIME_KEYFRAMES[-1][1]
        span = 0.0
    scene = _lerp_palette(before, after, span)

    # Season hue into the base sky/water (stronger in a storm).
    shift_colour, calm_factor, storm_factor = _SEASON_SKY_SHIFT.get(
        season, ("#ffffff", 0.0, 0.0)
    )
    factor = storm_factor if storm else calm_factor
    if factor:
        scene["sky"] = tuple(
            _lerp_colour(stop, shift_colour, factor) for stop in scene["sky"]
        )
        scene["water"] = tuple(
            _lerp_colour(stop, shift_colour, factor) for stop in scene["water"]
        )
        scene["surface"] = _lerp_colour(
            scene["surface"], shift_colour, factor * 0.5
        )

    orb_x, orb_y, is_moon = _orb_position(total)
    scene["orb_x"] = orb_x
    scene["orb_y"] = orb_y
    scene["is_moon"] = is_moon
    scene["time_of_day"] = _time_of_day_for(total)
    scene["time_ist"] = f"{hour_ist % 24:02d}:{minute_ist % 60:02d}"

    if storm:
        # Darken, don't replace: the clock stays visible through rain.
        scene["sky"] = tuple(
            _lerp_colour(
                _darken_colour(stop, _STORM_DARKEN), _STORM_GREY,
                _STORM_GREY_BLEND,
            )
            for stop in scene["sky"]
        )
        scene["water"] = tuple(
            _darken_colour(stop, _STORM_DARKEN) for stop in scene["water"]
        )
        scene["surface"] = _darken_colour(scene["surface"], _STORM_DARKEN)
        scene["silhouette"] = _darken_colour(scene["silhouette"], _STORM_DARKEN)
        scene["sand"] = _darken_colour(scene["sand"], _STORM_DARKEN)
        scene["orb"] = _darken_colour(scene["orb"], 0.75)
        scene["whale"] = {
            key: _darken_colour(value, _STORM_DARKEN)
            for key, value in scene["whale"].items()
        }
        scene["stars"] = int(round(scene["stars"] * 0.35))
        scene["rays"] = 0.0
    return scene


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
    metrics = state.get("metrics")
    if not isinstance(metrics, dict):
        metrics = {}
    # Clock: the IST hour/minute drive the continuous sky. Prefer the
    # metrics echo (what living.state writes); fall back to top-level
    # minute_ist / hour_ist, then to noon. ``palette`` in the input is
    # only a label — the clock is the truth, so it is re-derived here
    # and a stale bucket can never override the time.
    hour_ist = int(_clamp(_as_float(
        metrics.get("hour_ist", state.get("hour_ist", 12)), 0), 0, 23))
    minute_ist = int(_clamp(_as_float(
        metrics.get("minute_ist", state.get("minute_ist", 0)), 0), 0, 59))
    total_minutes = hour_ist * 60 + minute_ist
    palette = _time_of_day_for(total_minutes)
    season = state.get("season")
    if season not in _SEASON_TINTS:
        season = "summer"
    whale_speed = _as_float(state.get("whale_speed"), 32.0)
    if whale_speed <= 0:
        whale_speed = 32.0
    # Koi school: the state's own list (one entry per koi, with its
    # language colour/share/scale) wins; otherwise a generic school
    # of koi_count, as older states carry.
    raw_school = state.get("koi_school")
    koi_school = []
    if isinstance(raw_school, list):
        for entry in raw_school:
            if not isinstance(entry, dict):
                continue
            scale = _clamp(_as_float(entry.get("scale"), 1.0), 0.5, 2.0)
            koi_school.append(
                {
                    "language": entry.get("language")
                    if isinstance(entry.get("language"), str)
                    else None,
                    "color": entry.get("color")
                    if isinstance(entry.get("color"), str)
                    else None,
                    "share": _as_float(entry.get("share"), 0.0),
                    "scale": scale,
                }
            )
    koi_count = int(_clamp(_as_float(state.get("koi_count"), 3), 0, 16))
    if not koi_school:
        koi_school = [
            {"language": None, "color": None, "share": 0.0, "scale": 1.0}
            for _ in range(koi_count)
        ]
    else:
        koi_count = len(koi_school)
    return {
        "label": label,
        "energy": _clamp(_as_float(state.get("energy"), 0.3), 0.0, 1.0),
        "whale_speed": _clamp(whale_speed, 4.0, 120.0),
        "koi_count": koi_count,
        "koi_school": koi_school,
        "koi_gather": _clamp(_as_float(state.get("koi_gather"), 0.35), 0.0, 1.0),
        "turtle_count": int(
            _clamp(_as_float(state.get("turtle_count"), 2), 0, 8)
        ),
        "eel_count": int(_clamp(_as_float(state.get("eel_count"), 1), 0, 8)),
        "plant_count": int(
            _clamp(_as_float(state.get("plant_count"), 9), 0, 16)
        ),
        "bubble_density": _clamp(
            _as_float(state.get("bubble_density"), 0.25), 0.0, 1.0
        ),
        "palette": palette,
        "time_of_day": palette,
        "time_ist": f"{hour_ist:02d}:{minute_ist:02d}",
        "hour_ist": hour_ist,
        "minute_ist": minute_ist,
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
        f"A pixel-art ocean panel in a {state['label']} state at "
        f"{state['time_ist']} IST ({state['time_of_day']}, "
        f"{state['season']} season)."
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
            "Storm: rain streaks and a choppy surface, because CI is "
            "failing — but the sky, sun and moon still follow the clock, "
            "so a storm at noon looks brighter than a storm at midnight."
        )
    parts.append(
        f"The whale crosses every {_fmt(state['whale_speed'])} seconds; "
        f"{state['koi_count']} koi swim the whole panel "
        f"(gather {_fmt(state['koi_gather'])}); "
        f"{state['turtle_count']} turtles glide near the seafloor; "
        f"{state['eel_count']} eels slither mid-water; "
        f"bubble density {_fmt(state['bubble_density'])}."
    )
    languages = [
        entry.get("language")
        for entry in state["koi_school"]
        if isinstance(entry, dict) and entry.get("language")
    ]
    if languages:
        seen = []
        for language in languages:
            if language not in seen:
                seen.append(language)
        parts.append(
            "Koi colours are the top languages by code bytes: "
            + ", ".join(seen)
            + "."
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

def _sky_and_orb(scene, rng):
    parts = [f'<rect x="0" y="0" width="{_CANVAS_W}" height="{_HORIZON + 2}" '
             f'fill="url(#skyGradient)"/>']
    # Stars (night/dusk/dawn only; the count comes from the interpolated
    # scene, so they fade in gradually after dark and thin out in a storm).
    for _ in range(scene["stars"]):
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
    # Sun or moon on its arc, with a soft halo.
    orb_x = scene["orb_x"]
    orb_y = scene["orb_y"]
    parts.append(
        f'<circle class="orb-halo" cx="{_fmt(orb_x)}" cy="{_fmt(orb_y)}" r="46" '
        f'fill="{scene["orb"]}" opacity="0.18"/>'
        f'<circle class="orb" cx="{_fmt(orb_x)}" cy="{_fmt(orb_y)}" r="27" '
        f'fill="{scene["orb"]}"/>'
    )
    if scene["is_moon"]:
        # Crescent shadow so the orb reads as a moon.
        parts.append(
            f'<circle class="orb-shadow" cx="{_fmt(orb_x + 13)}" cy="{_fmt(orb_y - 7)}" '
            f'r="23" fill="{scene["sky"][1]}"/>'
        )
    # Pixel clouds drifting slowly across the sky.
    cloud_fill = "#ffffff" if scene["time_of_day"] == "day" else scene["sky"][2]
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
    silhouette = scene["silhouette"]
    for x, y, w, h in (
        (0, 138, 150, 19), (0, 126, 96, 14), (0, 116, 54, 12),
        (742, 140, 158, 17), (792, 128, 108, 14), (838, 118, 62, 12),
    ):
        parts.append(
            f'<rect class="headland" x="{x}" y="{y}" width="{w}" height="{h}" '
            f'fill="{silhouette}"/>'
        )
    return parts


def _water(scene, rng, energy, plant_count=9):
    parts = [f'<rect x="0" y="{_HORIZON}" width="{_CANVAS_W}" '
             f'height="{_CANVAS_H - _HORIZON}" fill="url(#waterGradient)"/>']
    # Light rays slanting down from the surface (never in a storm).
    if scene["rays"] > 0:
        for index in range(5):
            x = 90 + index * 175 + rng.uniform(-24, 24)
            parts.append(
                f'<polygon class="ray" points="{_fmt(x)},{_HORIZON} '
                f'{_fmt(x + 42)},{_HORIZON} {_fmt(x + 96)},{_CANVAS_H} '
                f'{_fmt(x + 18)},{_CANVAS_H}" fill="#ffffff" '
                f'opacity="{_fmt(scene["rays"])}"/>'
            )
    # Sea floor, rocks and swaying pixel seaweed.
    parts.append(
        f'<rect class="seafloor" x="0" y="{_CANVAS_H - 26}" width="{_CANVAS_W}" '
        f'height="26" fill="{scene["sand"]}" opacity="0.55"/>'
    )
    for _ in range(7):
        x = rng.uniform(30, _CANVAS_W - 30)
        rx = rng.uniform(16, 40)
        parts.append(
            f'<ellipse class="rock" cx="{_fmt(x)}" cy="{_CANVAS_H - 14}" '
            f'rx="{_fmt(rx)}" ry="11" fill="{scene["silhouette"]}" opacity="0.7"/>'
        )
    # Seaweed: one stalk per ~20 public repos (state["plant_count"]),
    # rooted in the seabed, swaying with its own phase so the bed
    # never moves as a single sheet.
    for _ in range(max(0, plant_count)):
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


def _surface(scene, storm, energy):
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
        f'stroke="{scene["surface"]}" stroke-width="3" '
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


def _whale(state, scene):
    pixel = 6
    whale_w = len(_WHALE_BITMAP[0]) * pixel
    speed = state["whale_speed"]
    # Negative begin: the whale is already mid-crossing on first paint,
    # never an empty panel waiting for it to swim in.
    begin = -speed * 0.38
    rects = "".join(_bitmap_rects(_WHALE_BITMAP, scene["whale"], pixel, "whale-pixel"))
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
    swim = _SEASON_SWIM.get(state["season"], 1.0)
    bob_dur = (5.5 - state["energy"] * 2.0) / swim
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


def _cubic_point(p0, p1, p2, p3, t):
    """Point on a cubic Bezier at parameter ``t`` (0..1)."""
    mt = 1.0 - t
    return (
        mt ** 3 * p0[0] + 3 * mt * mt * t * p1[0]
        + 3 * mt * t * t * p2[0] + t ** 3 * p3[0],
        mt ** 3 * p0[1] + 3 * mt * mt * t * p1[1]
        + 3 * mt * t * t * p2[1] + t ** 3 * p3[1],
    )


def _spread_fracs(points, fracs):
    """Nudge path fractions so no two t=0 positions coincide.

    A fully gathered school is *supposed* to swim close — a real
    school overlaps — but no two koi may start stacked on one point.
    Deterministic repulsion: while any pair of t=0 centres is closer
    than 55px, shift the later koi's fraction along its path.
    ``points`` is a list of (p0, p1, p2, p3) path control points;
    returns the adjusted fractions.
    """
    fracs = list(fracs)
    positions = [
        _cubic_point(*pts, frac) for pts, frac in zip(points, fracs)
    ]
    for _ in range(80):
        worst = None
        worst_dist = 55.0
        for i in range(len(positions)):
            for j in range(i + 1, len(positions)):
                dx = positions[i][0] - positions[j][0]
                dy = positions[i][1] - positions[j][1]
                dist = math.hypot(dx, dy)
                if dist < worst_dist:
                    worst_dist = dist
                    worst = j
        if worst is None:
            break
        fracs[worst] = (fracs[worst] + 0.045) % 1.0
        positions[worst] = _cubic_point(
            *points[worst], fracs[worst]
        )
    return fracs


def _koi_school(state, rng):
    """Koi swim the whole panel on their own paths.

    Every koi gets a distinct SMIL ``animateMotion`` path across the
    full 900px width — no two koi share a path, a speed, a direction
    or a depth lane. Paths undulate gently (cubic Bezier, +/-20px);
    direction alternates (right-to-left koi are flipped so they
    still face where they swim); durations are distinct per koi and
    scale with energy and the season tempo. ``koi_gather`` (merged
    PRs) tightens the depth band the lanes are drawn from: a fully
    gathered school swims a narrow band around the centre, a
    scattered school uses the whole water column. Negative ``begin``
    puts every koi mid-path on first paint, and the begin fractions
    follow a golden-ratio spread so no two koi start on top of each
    other. Each koi wears its language's GitHub colour and its size
    scale from the state school; generic koi cycle the old variants.
    """
    school = state["koi_school"]
    count = len(school)
    gather = state["koi_gather"]
    pixel = 4
    koi_w = len(_KOI_BITMAP[0]) * pixel
    # Depth band: gather 0 -> whole water column (200..405);
    # gather 1 -> a narrower band around the centre (290..380) — a
    # school, not a pile: six lanes in 90px still read as separate
    # depths, and the repulsion pass keeps the fish from stacking.
    band_top = 200 + 90 * gather
    band_bottom = 405 - 25 * gather
    lanes = 6
    # First pass: lanes, directions, durations, paths and golden-ratio
    # begin fractions — then a deterministic repulsion pass so no two
    # koi start stacked on one point (see _spread_fracs).
    specs = []
    for index, entry in enumerate(school):
        scale = entry["scale"]
        lane = index % lanes
        lane_y = band_top + (band_bottom - band_top) * (
            lane / (lanes - 1) if lanes > 1 else 0.5
        )
        y0 = _clamp(lane_y + rng.uniform(-8, 8), 195, 408)
        reverse = index % 2 == 1
        tempo = (0.7 + state["energy"] * 0.6) * _SEASON_SWIM.get(
            state["season"], 1.0
        )
        dur = (24.0 + index * 1.7 + (index % 3) * 3.0) / tempo
        frac = (index * 0.6180339887) % 1.0
        u1 = rng.uniform(-20, 20)
        u2 = rng.uniform(-20, 20)
        if reverse:
            p0 = (990.0, y0)
            p1 = (660.0, y0 + u1)
            p2 = (300.0, y0 + u2)
            p3 = (-90.0, y0)
        else:
            p0 = (-90.0, y0)
            p1 = (240.0, y0 + u1)
            p2 = (600.0, y0 + u2)
            p3 = (990.0, y0)
        specs.append(
            {
                "entry": entry,
                "scale": scale,
                "reverse": reverse,
                "dur": dur,
                "frac": frac,
                "points": (p0, p1, p2, p3),
            }
        )
    fracs = _spread_fracs(
        [spec["points"] for spec in specs],
        [spec["frac"] for spec in specs],
    )
    for spec, frac in zip(specs, fracs):
        spec["frac"] = frac
        spec["begin"] = -spec["dur"] * frac
    parts = []
    for index, spec in enumerate(specs):
        entry = spec["entry"]
        scale = spec["scale"]
        p0, p1, p2, p3 = spec["points"]
        path = (
            f"M {_fmt(p0[0])} {_fmt(p0[1])} "
            f"C {_fmt(p1[0])} {_fmt(p1[1])}, {_fmt(p2[0])} {_fmt(p2[1])}, "
            f"{_fmt(p3[0])} {_fmt(p3[1])}"
        )
        colours = _koi_colours(entry, index)
        rects = "".join(_bitmap_rects(_KOI_BITMAP, colours, pixel, "koi-pixel"))
        if spec["reverse"]:
            inner_transform = (
                f' transform="translate({_fmt(koi_w * scale)} 0) '
                f'scale(-{_fmt(scale)} {_fmt(scale)})"'
            )
        else:
            inner_transform = f' transform="scale({_fmt(scale)})"'
        parts.append(
            f'<g class="koi">'
            f'<animateMotion dur="{_fmt(spec["dur"])}s" '
            f'begin="{_fmt(spec["begin"])}s" '
            f'repeatCount="indefinite" path="{path}"/>'
            f'<g{inner_transform}>{rects}</g></g>'
        )
    return parts


def _turtles(state, rng):
    """Turtles: the repo fleet, gliding slowly near the seafloor.

    One turtle per ~30 public repos (state["turtle_count"], 1..5).
    Each glides the full width on its own straight, slow path
    (55-90s per crossing — the slowest creatures in the panel),
    at its own depth just above the sand, alternating direction,
    negative begin so they are mid-glide on first paint.
    """
    count = state["turtle_count"]
    pixel = 4
    turtle_w = len(_TURTLE_BITMAP[0]) * pixel
    parts = []
    for index in range(count):
        y = 384 + index * 7 + rng.uniform(-3, 3)
        reverse = index % 2 == 1
        dur = 55.0 + index * 8.0 + rng.uniform(0, 5)
        frac = ((index * 0.6180339887) + 0.25) % 1.0
        begin = -dur * frac
        if reverse:
            path = f"M 990 {_fmt(y)} L -110 {_fmt(y)}"
        else:
            path = f"M -110 {_fmt(y)} L 990 {_fmt(y)}"
        rects = "".join(
            _bitmap_rects(_TURTLE_BITMAP, _TURTLE_COLOURS, pixel, "turtle-pixel")
        )
        if reverse:
            inner_transform = (
                f' transform="translate({_fmt(turtle_w)} 0) scale(-1 1)"'
            )
        else:
            inner_transform = ""
        parts.append(
            f'<g class="turtle">'
            f'<animateMotion dur="{_fmt(dur)}s" begin="{_fmt(begin)}s" '
            f'repeatCount="indefinite" path="{path}"/>'
            f'<g{inner_transform}>{rects}</g></g>'
        )
    return parts


def _eels(state, rng):
    """Eels: recent commits, slithering quickly mid-water.

    One eel per ~500 commits in 7 days (state["eel_count"], 1..4).
    Each eel is a chain of segments drawn on a sine wave, carried
    along its own wavy path across the panel (9-15s per crossing)
    with a fast side-to-side wiggle, at its own depth, negative
    begin so they are mid-slither on first paint.
    """
    count = state["eel_count"]
    parts = []
    for index in range(count):
        y = 225 + index * 32 + rng.uniform(-8, 8)
        reverse = index % 2 == 1
        dur = 9.0 + index * 1.9 + rng.uniform(0, 1.5)
        frac = ((index * 0.6180339887) + 0.5) % 1.0
        begin = -dur * frac
        # Wavy path: two S-curves across the panel.
        if reverse:
            path = (
                f"M 980 {_fmt(y)} "
                f"C 760 {_fmt(y - 26)}, 620 {_fmt(y + 26)}, 450 {_fmt(y)} "
                f"S 140 {_fmt(y - 26)}, -80 {_fmt(y)}"
            )
        else:
            path = (
                f"M -80 {_fmt(y)} "
                f"C 140 {_fmt(y + 26)}, 280 {_fmt(y - 26)}, 450 {_fmt(y)} "
                f"S 760 {_fmt(y + 26)}, 980 {_fmt(y)}"
            )
        # Sine-wave body: 12 segments, 6px each, alternating up/down.
        segments = []
        for step in range(12):
            offset_y = 6 * math.sin(step * math.pi / 3)
            shade = "#5b4a8a" if step % 2 == 0 else "#6e5aa5"
            segments.append(
                f'<rect x="{step * 6}" y="{_fmt(offset_y)}" width="7" '
                f'height="6" fill="{shade}"/>'
            )
        # Head + eye at the leading end.
        segments.append(
            '<rect x="70" y="-2" width="8" height="9" fill="#4a3a75"/>'
            '<rect x="74" y="0" width="3" height="3" fill="#f4f1de"/>'
        )
        body = "".join(segments)
        if reverse:
            body_transform = ' transform="translate(78 0) scale(-1 1)"'
        else:
            body_transform = ""
        wiggle_dur = 1.1 + index * 0.15
        parts.append(
            f'<g class="eel">'
            f'<animateMotion dur="{_fmt(dur)}s" begin="{_fmt(begin)}s" '
            f'repeatCount="indefinite" path="{path}"/>'
            f'<g><animateTransform attributeName="transform" type="translate" '
            f'values="0 0;0 -5;0 0" dur="{_fmt(wiggle_dur)}s" '
            f'repeatCount="indefinite"/>'
            f'<g{body_transform}>{body}</g></g></g>'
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


def _season_particles(state, scene, rng):
    """Season particles in the sky band (0..horizon), seeded by ``rng``.

    Winter snowflakes, spring blossom petals, summer sun rays, monsoon
    drizzle, autumn leaves. Monsoon drizzle uses class ``drizzle`` —
    thinner, fewer and slower than storm ``rain`` — and is skipped
    entirely while storming, so storm rain stays the only rain then.
    Winter in a storm is a snowstorm, not a dusting: twice as many
    flakes, bigger (3-6px vs 2-3px), fully opaque and falling faster
    with a stronger sideways wind, so the snow reads through the 80
    rain streaks instead of being drowned by them. Rain and snow are
    drawn together in a storm — rain never hides the snow. Spring
    petals and autumn leaves also thicken in a storm (24 -> 36), so
    every season stays visible through rain.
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
        for _ in range(36 if storm else 24):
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
        orb_x = scene["orb_x"]
        orb_y = scene["orb_y"]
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
                f'x2="{_fmt(x2)}" y2="{_fmt(y2)}" stroke="{scene["orb"]}" '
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
        for _ in range(36 if storm else 24):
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
    text = (
        f"{label} · {state['time_ist']} IST · "
        f"{state['time_of_day']} · {state['season']}"
    )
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

    # Continuous scene: sky/water/orb follow the IST clock; a storm
    # only darkens them, never replaces them.
    scene_colours = _scene_palette(
        state["hour_ist"], state["minute_ist"], state["season"], state["storm"]
    )
    rng = _seeded_rng(state)
    title, desc = _title_and_desc(state)
    tint_colour, tint_opacity = _SEASON_TINTS[state["season"]]
    if state["storm"]:
        tint_opacity = min(
            tint_opacity * _SEASON_TINT_STORM_BOOST, _SEASON_TINT_MAX_OPACITY
        )
        # Darken the tint itself in a storm: a light tint at 0.30 over a
        # near-black night sky would otherwise make storm-night read
        # brighter than a calm night. The season hue survives (the sky
        # shift and particles carry it too); the lift does not.
        tint_colour = _darken_colour(tint_colour, 0.55)

    sky_stops = "".join(
        f'<stop offset="{offset}" stop-color="{colour}"/>'
        for offset, colour in zip(("0", "0.55", "1"), scene_colours["sky"])
    )
    water_stops = "".join(
        f'<stop offset="{offset}" stop-color="{colour}"/>'
        for offset, colour in zip(("0", "1"), scene_colours["water"])
    )

    scene = []
    scene += _sky_and_orb(scene_colours, rng)
    scene += _water(scene_colours, rng, state["energy"], state["plant_count"])
    scene += _bubbles_and_plankton(state, rng)
    scene += _koi_school(state, rng)
    scene += _turtles(state, rng)
    scene += _eels(state, rng)
    scene += _whale(state, scene_colours)
    scene += _surface(scene_colours, state["storm"], state["energy"])
    scene += _season_particles(state, scene_colours, rng)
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
        f'rx="17" fill="none" stroke="{scene_colours["surface"]}" '
        f'stroke-opacity="0.35" stroke-width="2"/>'
        f"</g></svg>"
    )
    return svg
