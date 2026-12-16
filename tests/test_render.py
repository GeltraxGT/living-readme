"""Tests for living.render (Slice B, issue #2).

Stdlib only. Covers the CONTRACT.md render rules: valid self-contained
animated SVG, bitmap whale/koi rects, honest state mapping (whale speed,
koi count/gather, bubble density, palettes, season tint, storm-only
rain), determinism, accessibility text with simulated labelling,
robustness to partial state, and CLI end-to-end generation.
"""

import json
import re
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from living.render import render_svg
from living.state import PRESETS, compute_state

REPO_ROOT = Path(__file__).resolve().parents[1]
SVG_NS = "{http://www.w3.org/2000/svg}"


def make_state(**overrides):
    state = {
        "label": "busy",
        "energy": 0.8,
        "whale_speed": 20.0,
        "koi_count": 7,
        "koi_gather": 0.5,
        "bubble_density": 0.5,
        "palette": "day",
        "season": "summer",
        "storm": False,
        "metrics": {
            "commits_7d": 48,
            "contributions_7d": 72,
            "merged_prs_7d": 6,
            "open_prs": 4,
            "failing_ci_repos": 0,
            "hour_ist": 14,
            "month": 7,
            "username": "GeltraxGT",
        },
        "simulated": False,
    }
    state.update(overrides)
    return state


def parse(svg):
    return ET.fromstring(svg)


def by_class(root, css_class):
    return [
        element
        for element in root.iter()
        if css_class in (element.get("class") or "").split()
    ]


def text_of(root, tag):
    element = root.find(f"{SVG_NS}{tag}")
    return "" if element is None else (element.text or "")


class RenderSvgTest(unittest.TestCase):
    def test_valid_xml_svg_root_and_default_size(self):
        root = parse(render_svg(make_state()))
        self.assertEqual(root.tag, f"{SVG_NS}svg")
        self.assertEqual(root.get("width"), "900")
        self.assertEqual(root.get("height"), "450")
        self.assertEqual(root.get("viewBox"), "0 0 900 450")

    def test_width_height_parameters_honoured(self):
        root = parse(render_svg(make_state(), width=600, height=300))
        self.assertEqual(root.get("width"), "600")
        self.assertEqual(root.get("height"), "300")
        self.assertEqual(root.get("viewBox"), "0 0 600 300")

    def test_deterministic_byte_identical(self):
        state = make_state()
        self.assertEqual(render_svg(state), render_svg(dict(state)))
        # Dict key order must not matter.
        reordered = dict(reversed(list(state.items())))
        self.assertEqual(render_svg(state), render_svg(reordered))

    def test_no_scripts_or_external_references(self):
        for state in (make_state(), make_state(storm=True, label="storm")):
            svg = render_svg(state)
            self.assertNotIn("<script", svg.lower())
            self.assertNotIn("href", svg.lower())
            self.assertNotIn("https://", svg)
            # The xmlns namespace identifier is the only URL allowed; it
            # is an identifier, never fetched. Everything else is banned.
            without_xmlns = svg.replace(
                'xmlns="http://www.w3.org/2000/svg"', ""
            )
            self.assertNotIn("http://", without_xmlns)
            self.assertNotIn("url(http", svg)

    def test_animated_with_smil(self):
        root = parse(render_svg(make_state()))
        animations = [
            element
            for element in root.iter()
            if element.tag.endswith(("animate", "animateTransform"))
        ]
        self.assertGreater(len(animations), 20)

    def test_pixel_whale_and_koi_are_rects(self):
        root = parse(render_svg(make_state()))
        self.assertGreater(len(by_class(root, "whale-pixel")), 30)
        self.assertGreater(len(by_class(root, "koi-pixel")), 50)

    def test_whale_duration_reflects_whale_speed(self):
        for speed in (14.0, 20.0, 41.45, 48.0):
            root = parse(render_svg(make_state(whale_speed=speed)))
            whale = by_class(root, "whale")[0]
            crossing = whale.find(f"{SVG_NS}animateTransform")
            self.assertIsNotNone(crossing)
            self.assertEqual(crossing.get("dur"), f"{speed:g}s")

    def test_koi_count_matches_state(self):
        for count in (0, 1, 3, 7, 10):
            root = parse(render_svg(make_state(koi_count=count)))
            self.assertEqual(len(by_class(root, "koi")), count)

    def test_koi_cluster_as_gather_rises(self):
        def x_spread(gather):
            svg = render_svg(make_state(koi_count=10, koi_gather=gather))
            xs = [
                float(match)
                for match in re.findall(
                    r'class="koi" transform="translate\(([\d.]+)', svg
                )
            ]
            self.assertEqual(len(xs), 10)
            return max(xs) - min(xs)

        self.assertLess(x_spread(1.0), x_spread(0.0) / 2)

    def test_bubble_count_increases_with_density(self):
        counts = []
        for density in (0.0, 0.25, 0.5, 1.0):
            root = parse(render_svg(make_state(bubble_density=density)))
            counts.append(len(by_class(root, "bubble")))
        self.assertEqual(counts, sorted(counts))
        self.assertLess(counts[0], counts[-1])

    def test_storm_adds_rain_and_choppy_surface(self):
        storm_root = parse(
            render_svg(make_state(storm=True, label="storm", palette="day"))
        )
        self.assertGreater(len(by_class(storm_root, "rain")), 20)
        surface = by_class(storm_root, "surface")[0]
        self.assertIn("storm", surface.get("class").split())

    def test_non_storm_has_no_rain_any_season(self):
        for season in ("winter", "summer", "monsoon", "autumn"):
            root = parse(render_svg(make_state(season=season, storm=False)))
            self.assertEqual(by_class(root, "rain"), [], season)

    def test_storm_forces_dark_palette(self):
        # Even with palette=day, a storm renders the dark storm gradient,
        # not the day gradient.
        day_svg = render_svg(make_state(palette="day", storm=False))
        storm_svg = render_svg(make_state(palette="day", storm=True, label="storm"))
        self.assertNotEqual(day_svg, storm_svg)
        self.assertIn("#0d1420", storm_svg)  # storm sky top
        self.assertNotIn("#5fb6dd", storm_svg)  # day sky top

    def test_palettes_differ(self):
        rendered = {
            palette: render_svg(make_state(palette=palette))
            for palette in ("dawn", "day", "dusk", "night")
        }
        self.assertEqual(len(set(rendered.values())), 4)
        for svg in rendered.values():
            self.assertIn("skyGradient", svg)
            self.assertIn("waterGradient", svg)

    def test_seasons_tint_differently(self):
        rendered = {
            season: render_svg(make_state(season=season))
            for season in ("winter", "summer", "monsoon", "autumn")
        }
        self.assertEqual(len(set(rendered.values())), 4)
        for svg in rendered.values():
            self.assertIn('class="season-tint"', svg)

    def test_title_and_desc_describe_state_and_metrics(self):
        root = parse(render_svg(make_state()))
        title = text_of(root, "title")
        desc = text_of(root, "desc")
        self.assertIn("busy", title)
        self.assertIn("busy", desc)
        self.assertIn("48 commits", desc)
        self.assertIn("GeltraxGT", desc)
        self.assertIn("real GitHub activity", desc)
        self.assertNotIn("Simulated", desc)

    def test_simulated_labelled_honestly(self):
        root = parse(render_svg(make_state(simulated=True)))
        self.assertIn("simulated", text_of(root, "title").lower())
        desc = text_of(root, "desc")
        self.assertIn("Simulated preview data", desc)
        self.assertIn("not real GitHub activity", desc)

    def test_all_presets_render(self):
        self.assertEqual(set(PRESETS), {"calm", "busy", "storm", "night"})
        for name, preset in PRESETS.items():
            with self.subTest(preset=name):
                state = compute_state(preset)
                svg = render_svg(state)
                root = parse(svg)
                self.assertEqual(len(by_class(root, "koi")), state["koi_count"])
                self.assertIn("Simulated", text_of(root, "desc"))
                if state["storm"]:
                    self.assertGreater(len(by_class(root, "rain")), 0)
                else:
                    self.assertEqual(by_class(root, "rain"), [])

    def test_missing_and_partial_state_is_robust(self):
        for state in (
            {},
            None,
            {"label": "busy"},
            {"palette": "bogus", "season": "bogus", "whale_speed": "fast"},
            {"koi_count": -3, "bubble_density": 9, "koi_gather": -1},
            {"metrics": "not-a-dict", "storm": True},
        ):
            with self.subTest(state=repr(state)):
                root = parse(render_svg(state))
                self.assertTrue(text_of(root, "title"))
                self.assertTrue(text_of(root, "desc"))

    def test_file_size_sane_at_max_density(self):
        svg = render_svg(
            make_state(
                storm=True,
                label="storm",
                koi_count=10,
                bubble_density=1.0,
                palette="night",
            )
        )
        self.assertLess(len(svg.encode("utf-8")), 300_000)

    def test_escaping_of_username(self):
        state = make_state()
        state["metrics"] = {"username": 'a<b>&"c'}
        root = parse(render_svg(state))  # must stay valid XML
        self.assertIn('a<b>&"c', text_of(root, "desc"))

    # --- Seasons and festivals (Slice B follow-up) ---

    def test_season_particles_per_season(self):
        expected = {
            "winter": ("snowflake", 36),
            "spring": ("petal", 24),
            "summer": ("sun-ray", 8),
            "monsoon": ("drizzle", 28),
            "autumn": ("leaf", 24),
        }
        all_classes = {cls for cls, _ in expected.values()}
        for season, (css_class, count) in expected.items():
            with self.subTest(season=season):
                root = parse(render_svg(make_state(season=season)))
                self.assertEqual(
                    len(by_class(root, css_class)), count, season
                )
                for other in all_classes - {css_class}:
                    self.assertEqual(
                        by_class(root, other), [],
                        f"{season} must not render {other}",
                    )

    def test_winter_storm_is_a_snowstorm_not_a_dusting(self):
        # Regression: the committed Dec panel (winter + storm, 2 failing
        # CI) shipped 0 snowflakes — the pre-season refresh predated the
        # snow code and nothing re-checked the asset. In a storm the
        # snow must be unmistakable through the rain: more, bigger,
        # fully opaque and faster-falling flakes, with rain alongside.
        root = parse(
            render_svg(make_state(season="winter", storm=True, label="storm"))
        )
        flakes = by_class(root, "snowflake")
        self.assertEqual(len(flakes), 72)
        self.assertEqual(len(by_class(root, "rain")), 80)
        self.assertTrue(all(float(f.get("width")) >= 3 for f in flakes))
        self.assertTrue(all(f.get("opacity") == "1" for f in flakes))
        durations = [
            float(a.get("dur")[:-1])
            for f in flakes
            for a in f.iter()
            if a.tag.endswith("animateTransform")
        ]
        self.assertEqual(len(durations), 72)
        self.assertLess(max(durations), 8.5)

    def test_winter_calm_keeps_the_36_flake_baseline(self):
        root = parse(render_svg(make_state(season="winter", storm=False)))
        self.assertEqual(len(by_class(root, "snowflake")), 36)
        self.assertEqual(by_class(root, "rain"), [])

    def test_committed_living_svg_matches_committed_state(self):
        # The refresh workflow regenerates assets/living.svg, but a
        # render-code change can leave the committed asset stale until
        # the next 6-hourly run (exactly how the Dec panel lost its
        # snow). This test pins the two together: rendering the
        # committed state.json must reproduce the committed SVG, so a
        # PR that changes rendering without regenerating fails CI.
        state = json.loads(
            (REPO_ROOT / "assets" / "state.json").read_text(encoding="utf-8")
        )
        committed = (REPO_ROOT / "assets" / "living.svg").read_text(
            encoding="utf-8"
        )
        self.assertEqual(render_svg(state) + "\n", committed)
        root = parse(committed)
        if state.get("season") == "winter":
            self.assertGreater(len(by_class(root, "snowflake")), 0)
        if state.get("storm"):
            self.assertGreater(len(by_class(root, "rain")), 0)

    def test_monsoon_drizzle_is_not_storm_rain(self):
        root = parse(render_svg(make_state(season="monsoon", storm=False)))
        self.assertGreater(len(by_class(root, "drizzle")), 0)
        self.assertEqual(by_class(root, "rain"), [])
        # Drizzle is thinner and fewer than storm rain.
        drizzle = by_class(root, "drizzle")[0]
        self.assertEqual(drizzle.get("stroke-width"), "1")

    def test_storm_monsoon_has_rain_not_drizzle(self):
        root = parse(
            render_svg(make_state(season="monsoon", storm=True, label="storm"))
        )
        self.assertGreater(len(by_class(root, "rain")), 20)
        self.assertEqual(by_class(root, "drizzle"), [])

    def test_festival_particles_per_kind(self):
        kinds = {
            "diyas": ("diya", 14),
            "fireworks": ("firework", 32),
            "lanterns": ("lantern", 10),
            "petals": ("festival-petal", 30),
            "snow": ("festival-snow", 30),
            "confetti": ("confetti", 36),
        }
        for kind, (css_class, count) in kinds.items():
            with self.subTest(kind=kind):
                festival = {
                    "id": "test-fest",
                    "name": "Test Fest",
                    "region": "India",
                    "colours": ["#ff0000", "#00ff00"],
                    "particle": kind,
                }
                svg = render_svg(make_state(festival=festival))
                root = parse(svg)
                self.assertEqual(len(by_class(root, css_class)), count, kind)
                # Festival accent wash uses the first festival colour.
                self.assertIn('class="festival-tint"', svg)
                self.assertIn('fill="#ff0000"', svg)

    def test_festival_caption_title_and_desc(self):
        festival = {
            "id": "diwali",
            "name": "Diwali",
            "region": "India",
            "colours": ["#ffb347", "#ff8c42"],
            "particle": "diyas",
        }
        svg = render_svg(make_state(festival=festival))
        root = parse(svg)
        self.assertIn("Diwali", text_of(root, "title"))
        self.assertIn("India", text_of(root, "title"))
        desc = text_of(root, "desc")
        self.assertIn("Diwali", desc)
        self.assertIn("India", desc)
        self.assertIn("diyas", desc)
        self.assertIn("Diwali", svg)  # caption pill
        self.assertIn("(India)", svg)

    def test_festival_name_string_fallback(self):
        svg = render_svg(make_state(festival_name="Holi"))
        root = parse(svg)
        # Bare name falls back to confetti particles + the name everywhere.
        self.assertGreater(len(by_class(root, "confetti")), 0)
        self.assertIn("Holi", text_of(root, "title"))
        self.assertIn("Holi", text_of(root, "desc"))
        self.assertIn("Holi", svg)

    def test_no_festival_no_festival_particles(self):
        root = parse(render_svg(make_state()))
        for css_class in (
            "diya", "firework", "lantern",
            "festival-petal", "festival-snow", "confetti",
        ):
            self.assertEqual(by_class(root, css_class), [], css_class)
        self.assertNotIn("festival-tint", render_svg(make_state()))

    def test_festival_does_not_hide_storm(self):
        festival = {
            "id": "diwali",
            "name": "Diwali",
            "region": "India",
            "colours": ["#ffb347"],
            "particle": "diyas",
        }
        root = parse(
            render_svg(
                make_state(season="monsoon", storm=True, label="storm",
                           festival=festival)
            )
        )
        self.assertGreater(len(by_class(root, "rain")), 20)
        surface = by_class(root, "surface")[0]
        self.assertIn("storm", surface.get("class").split())
        self.assertGreater(len(by_class(root, "diya")), 0)

    def test_festival_deterministic_and_robust(self):
        festival = {
            "id": "diwali",
            "name": "Diwali",
            "region": "India",
            "colours": ["#ffb347", "#ff8c42"],
            "particle": "fireworks",
        }
        state = make_state(festival=festival)
        self.assertEqual(render_svg(state), render_svg(dict(state)))
        for bad in (
            {"festival": {"name": "X", "particle": "bogus-kind"}},
            {"festival": {"name": "X", "colours": ["not-a-colour", 42]}},
            {"festival": "just a string"},
            {"festival": {"name": "  "}},
            {"festival": 42, "festival_name": ""},
            {"festival_name": "  "},
        ):
            with self.subTest(bad=repr(bad)):
                root = parse(render_svg(make_state(**bad)))
                self.assertTrue(text_of(root, "title"))

    def test_festival_unknown_particle_falls_back_to_confetti(self):
        festival = {"name": "Mystery", "particle": "meteor-shower"}
        root = parse(render_svg(make_state(festival=festival)))
        self.assertGreater(len(by_class(root, "confetti")), 0)


class CliIntegrationTest(unittest.TestCase):
    def test_generate_preset_end_to_end(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "x.svg"
            state_out = Path(tmp) / "x.json"
            result = subprocess.run(
                [
                    sys.executable, "-m", "living", "generate",
                    "--preset", "busy",
                    "--out", str(out),
                    "--state-out", str(state_out),
                ],
                cwd=REPO_ROOT,
                capture_output=True,
                text=True,
                timeout=60,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            root = parse(out.read_text(encoding="utf-8"))
            self.assertEqual(root.tag, f"{SVG_NS}svg")
            self.assertIn("Simulated", text_of(root, "desc"))
            state = json.loads(state_out.read_text(encoding="utf-8"))
            self.assertTrue(state["simulated"])
            self.assertEqual(state["label"], "busy")


if __name__ == "__main__":
    unittest.main()
