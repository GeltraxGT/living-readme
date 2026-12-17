"""Tests for living.cli.

The sibling slices (living.state / living.render / living.fetch) are
built in parallel, so every test substitutes fakes through
``sys.modules``. These tests must pass standalone, before those
modules exist, and keep passing after they land.
"""

import contextlib
import io
import json
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from living.cli import main

REPO_ROOT = Path(__file__).resolve().parent.parent


def make_fakes():
    """Fresh fake state/render/fetch modules recording their calls."""
    calls = {"compute_state": [], "render_svg": [], "fetch_activity": []}

    state = types.ModuleType("living.state")
    state.PRESETS = {
        "calm": {"commits_7d": 1, "hour_ist": 10, "month": 1, "simulated": True},
        "busy": {"commits_7d": 40, "hour_ist": 14, "month": 7, "simulated": True},
        "storm": {
            "commits_7d": 12,
            "failing_ci_repos": 2,
            "hour_ist": 18,
            "month": 7,
            "simulated": True,
        },
        "night": {"commits_7d": 3, "hour_ist": 23, "month": 12, "simulated": True},
    }

    def compute_state(activity):
        calls["compute_state"].append(dict(activity))
        return {
            "label": "storm" if activity.get("failing_ci_repos") else "calm",
            "energy": 0.5,
            "whale_speed": 24,
            "koi_count": 3,
            "koi_gather": 0.25,
            "bubble_density": 0.4,
            "palette": "day",
            "season": "winter",
            "storm": bool(activity.get("failing_ci_repos")),
            "metrics": dict(activity),
            "simulated": bool(activity.get("simulated", False)),
        }

    state.compute_state = compute_state

    render = types.ModuleType("living.render")

    def render_svg(state_dict, width=900, height=450):
        calls["render_svg"].append((dict(state_dict), width, height))
        return f'<svg xmlns="http://www.w3.org/2000/svg"><title>{state_dict["label"]}</title></svg>'

    render.render_svg = render_svg

    fetch = types.ModuleType("living.fetch")

    def fetch_activity(username, token=None):
        calls["fetch_activity"].append((username, token))
        return {
            "commits_7d": 9,
            "contributions_7d": 14,
            "merged_prs_7d": 2,
            "open_prs": 1,
            "failing_ci_repos": 0,
            "hour_ist": 11,
            "month": 12,
            "username": username,
        }

    fetch.fetch_activity = fetch_activity

    modules = {
        "living.state": state,
        "living.render": render,
        "living.fetch": fetch,
    }
    return modules, calls


class CliTestCase(unittest.TestCase):
    def setUp(self):
        self.modules, self.calls = make_fakes()
        patcher = mock.patch.dict(sys.modules, self.modules)
        patcher.start()
        self.addCleanup(patcher.stop)

        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)
        self.out = self.dir / "assets" / "living.svg"
        self.state_out = self.dir / "assets" / "state.json"

    def run_cli(self, *argv):
        """Run main() capturing output; returns (exit_code, stdout, stderr)."""
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = main(list(argv))
        return code, stdout.getvalue(), stderr.getvalue()

    def generate_args(self, *extra):
        return (
            "generate",
            "--out", str(self.out),
            "--state-out", str(self.state_out),
            *extra,
        )

    def read_state(self):
        return json.loads(self.state_out.read_text(encoding="utf-8"))


class TestPreset(CliTestCase):
    def test_preset_writes_svg_and_simulated_state(self):
        code, stdout, _ = self.run_cli(*self.generate_args("--preset", "storm"))
        self.assertEqual(code, 0)
        self.assertTrue(self.out.is_file())
        self.assertIn("<svg", self.out.read_text(encoding="utf-8"))
        state = self.read_state()
        self.assertIs(state["simulated"], True)
        self.assertEqual(state["label"], "storm")
        self.assertIn("simulated", stdout)

    def test_every_preset_is_simulated(self):
        for name in ("calm", "busy", "storm", "night"):
            with self.subTest(preset=name):
                code, _, _ = self.run_cli(*self.generate_args("--preset", name))
                self.assertEqual(code, 0)
                self.assertIs(self.read_state()["simulated"], True)

    def test_preset_never_fetches(self):
        code, _, _ = self.run_cli(*self.generate_args("--preset", "calm"))
        self.assertEqual(code, 0)
        self.assertEqual(self.calls["fetch_activity"], [])

    def test_preset_forces_simulated_even_if_compute_forgets(self):
        self.modules["living.state"].compute_state = lambda activity: {
            "label": "calm",
            "simulated": False,
        }
        code, _, _ = self.run_cli(*self.generate_args("--preset", "calm"))
        self.assertEqual(code, 0)
        self.assertIs(self.read_state()["simulated"], True)

    def test_preset_activity_is_not_mutated(self):
        code, _, _ = self.run_cli(*self.generate_args("--preset", "calm"))
        self.assertEqual(code, 0)
        # Username injection must not leak into the shared PRESETS dict.
        self.assertNotIn("username", self.modules["living.state"].PRESETS["calm"])
        activity = self.calls["compute_state"][0]
        self.assertEqual(activity["username"], "GeltraxGT")

    def test_missing_preset_definition_is_runtime_failure(self):
        del self.modules["living.state"].PRESETS["night"]
        code, _, stderr = self.run_cli(*self.generate_args("--preset", "night"))
        self.assertEqual(code, 1)
        self.assertIn("night", stderr)
        self.assertFalse(self.out.exists())


class TestData(CliTestCase):
    def write_snapshot(self, payload):
        path = self.dir / "snapshot.json"
        if isinstance(payload, str):
            path.write_text(payload, encoding="utf-8")
        else:
            path.write_text(json.dumps(payload), encoding="utf-8")
        return path

    def test_data_snapshot_generates_real_state(self):
        snapshot = self.write_snapshot({"commits_7d": 20, "hour_ist": 9, "month": 6})
        code, stdout, _ = self.run_cli(*self.generate_args("--data", str(snapshot)))
        self.assertEqual(code, 0)
        state = self.read_state()
        self.assertIs(state["simulated"], False)
        self.assertEqual(self.calls["fetch_activity"], [])
        activity = self.calls["compute_state"][0]
        self.assertEqual(activity["commits_7d"], 20)
        self.assertEqual(activity["username"], "GeltraxGT")  # default injected
        self.assertIn("real", stdout)

    def test_data_snapshot_username_is_preserved(self):
        snapshot = self.write_snapshot({"commits_7d": 1, "username": "someone-else"})
        code, _, _ = self.run_cli(*self.generate_args("--data", str(snapshot)))
        self.assertEqual(code, 0)
        self.assertEqual(self.calls["compute_state"][0]["username"], "someone-else")

    def test_missing_data_file_is_input_error(self):
        code, _, stderr = self.run_cli(
            *self.generate_args("--data", str(self.dir / "nope.json"))
        )
        self.assertEqual(code, 2)
        self.assertIn("nope.json", stderr)
        self.assertFalse(self.out.exists())

    def test_invalid_json_is_input_error(self):
        snapshot = self.write_snapshot("{not json")
        code, _, _ = self.run_cli(*self.generate_args("--data", str(snapshot)))
        self.assertEqual(code, 2)
        self.assertFalse(self.out.exists())

    def test_non_object_json_is_input_error(self):
        snapshot = self.write_snapshot([1, 2, 3])
        code, _, _ = self.run_cli(*self.generate_args("--data", str(snapshot)))
        self.assertEqual(code, 2)

    def test_non_numeric_activity_value_is_input_error(self):
        snapshot = self.write_snapshot({"commits_7d": "lots"})
        code, _, stderr = self.run_cli(*self.generate_args("--data", str(snapshot)))
        self.assertEqual(code, 2)
        self.assertIn("commits_7d", stderr)

    def test_boolean_activity_value_is_input_error(self):
        snapshot = self.write_snapshot({"commits_7d": True})
        code, _, _ = self.run_cli(*self.generate_args("--data", str(snapshot)))
        self.assertEqual(code, 2)


class TestFetch(CliTestCase):
    def test_fetch_uses_default_username(self):
        code, _, _ = self.run_cli(*self.generate_args("--fetch"))
        self.assertEqual(code, 0)
        self.assertEqual(self.calls["fetch_activity"], [("GeltraxGT", None)])
        self.assertIs(self.read_state()["simulated"], False)

    def test_fetch_uses_given_username(self):
        code, _, _ = self.run_cli(
            *self.generate_args("--fetch", "--username", "octocat")
        )
        self.assertEqual(code, 0)
        self.assertEqual(self.calls["fetch_activity"], [("octocat", None)])

    def test_no_source_flag_defaults_to_fetch(self):
        code, _, _ = self.run_cli(*self.generate_args())
        self.assertEqual(code, 0)
        self.assertEqual(len(self.calls["fetch_activity"]), 1)

    def test_fetch_failure_is_runtime_error_and_writes_nothing(self):
        def boom(username, token=None):
            raise ConnectionError("api.github.com unreachable")

        self.modules["living.fetch"].fetch_activity = boom
        code, _, stderr = self.run_cli(*self.generate_args("--fetch"))
        self.assertEqual(code, 1)
        self.assertIn("unreachable", stderr)
        self.assertFalse(self.out.exists())
        self.assertFalse(self.state_out.exists())


class TestUsageErrors(CliTestCase):
    def test_no_command_is_usage_error(self):
        code, _, _ = self.run_cli()
        self.assertEqual(code, 2)

    def test_unknown_command_is_usage_error(self):
        code, _, _ = self.run_cli("frobnicate")
        self.assertEqual(code, 2)

    def test_unknown_preset_is_usage_error(self):
        code, _, _ = self.run_cli(*self.generate_args("--preset", "hurricane"))
        self.assertEqual(code, 2)

    def test_sources_are_mutually_exclusive(self):
        code, _, _ = self.run_cli(
            *self.generate_args("--preset", "calm", "--fetch")
        )
        self.assertEqual(code, 2)
        code, _, _ = self.run_cli(
            *self.generate_args("--data", "x.json", "--preset", "calm")
        )
        self.assertEqual(code, 2)

    def test_unknown_flag_is_usage_error(self):
        code, _, _ = self.run_cli(*self.generate_args("--turbo"))
        self.assertEqual(code, 2)

    def test_invalid_username_is_input_error(self):
        for bad in ("", "-leading", "trailing-", "has space", "a/b", "x" * 40):
            with self.subTest(username=bad):
                code, _, _ = self.run_cli(
                    *self.generate_args("--preset", "calm", "--username", bad)
                )
                self.assertEqual(code, 2)

    def test_same_out_and_state_out_is_input_error(self):
        same = str(self.dir / "same.out")
        code, _, _ = self.run_cli(
            "generate", "--out", same, "--state-out", same, "--preset", "calm"
        )
        self.assertEqual(code, 2)
        self.assertFalse(Path(same).exists())

    def test_help_exits_zero(self):
        code, stdout, _ = self.run_cli("--help")
        self.assertEqual(code, 0)
        self.assertIn("generate", stdout)
        code, stdout, _ = self.run_cli("generate", "--help")
        self.assertEqual(code, 0)
        self.assertIn("--preset", stdout)


class TestRuntimeFailures(CliTestCase):
    def test_compute_failure_is_runtime_error(self):
        def boom(activity):
            raise ValueError("bad activity")

        self.modules["living.state"].compute_state = boom
        code, _, _ = self.run_cli(*self.generate_args("--preset", "calm"))
        self.assertEqual(code, 1)
        self.assertFalse(self.out.exists())

    def test_render_failure_is_runtime_error_and_writes_nothing(self):
        def boom(state_dict, width=900, height=450):
            raise RuntimeError("no pixels")

        self.modules["living.render"].render_svg = boom
        code, _, _ = self.run_cli(*self.generate_args("--preset", "calm"))
        self.assertEqual(code, 1)
        self.assertFalse(self.out.exists())
        self.assertFalse(self.state_out.exists())

    def test_non_dict_state_is_runtime_error(self):
        self.modules["living.state"].compute_state = lambda activity: "calm"
        code, _, _ = self.run_cli(*self.generate_args("--preset", "calm"))
        self.assertEqual(code, 1)

    def test_empty_svg_is_runtime_error(self):
        self.modules["living.render"].render_svg = lambda state_dict, **kw: "  "
        code, _, _ = self.run_cli(*self.generate_args("--preset", "calm"))
        self.assertEqual(code, 1)
        self.assertFalse(self.out.exists())

    def test_missing_sibling_module_is_runtime_error(self):
        # A None entry in sys.modules makes the import raise ImportError,
        # exactly like running before the parallel slice lands.
        with mock.patch.dict(sys.modules, {"living.state": None}):
            code, _, stderr = self.run_cli(*self.generate_args("--preset", "calm"))
        self.assertEqual(code, 1)
        self.assertIn("living.state", stderr)

    def test_unwritable_output_is_runtime_error(self):
        blocker = self.dir / "blocker"
        blocker.write_text("a file, not a directory", encoding="utf-8")
        code, _, _ = self.run_cli(
            "generate",
            "--out", str(blocker / "living.svg"),
            "--state-out", str(self.state_out),
            "--preset", "calm",
        )
        self.assertEqual(code, 1)


class TestOutputs(CliTestCase):
    def test_parent_directories_are_created(self):
        deep_out = self.dir / "a" / "b" / "panel.svg"
        deep_state = self.dir / "c" / "state.json"
        code, _, _ = self.run_cli(
            "generate",
            "--out", str(deep_out),
            "--state-out", str(deep_state),
            "--preset", "busy",
        )
        self.assertEqual(code, 0)
        self.assertTrue(deep_out.is_file())
        self.assertTrue(deep_state.is_file())

    def test_render_receives_computed_state(self):
        code, _, _ = self.run_cli(*self.generate_args("--preset", "busy"))
        self.assertEqual(code, 0)
        rendered_state, width, height = self.calls["render_svg"][0]
        self.assertEqual((width, height), (900, 450))  # contract defaults
        # The generation timestamp is stamped after rendering, so the
        # written state is the rendered state plus generated_at_*.
        written = self.read_state()
        for key in ("generated_at_utc", "generated_at_ist"):
            written.pop(key, None)
        self.assertEqual(rendered_state, written)

    def test_generated_at_is_stamped_fresh(self):
        from datetime import datetime, timezone

        code, _, _ = self.run_cli(*self.generate_args("--preset", "calm"))
        self.assertEqual(code, 0)
        state = self.read_state()
        self.assertIn("generated_at_utc", state)
        self.assertIn("generated_at_ist", state)
        generated = datetime.fromisoformat(
            state["generated_at_utc"].replace("Z", "+00:00"))
        age = (datetime.now(timezone.utc) - generated).total_seconds()
        self.assertGreaterEqual(age, 0.0)
        self.assertLess(age, 120.0)
        self.assertTrue(state["generated_at_ist"].endswith(" IST"))

    def test_generated_at_ignores_preview_time_and_date(self):
        """--time/--date preview the clock, never the stamp: a dusk
        preview generated at noon must not claim it was made at dusk."""
        code, _, _ = self.run_cli(*self.generate_args(
            "--preset", "busy", "--date", "2026-11-08", "--time", "23:00"))
        self.assertEqual(code, 0)
        state = self.read_state()
        # The fake compute_state echoes the activity as metrics, so
        # the preview clock shows up there (the real compute_state
        # also writes time_ist).
        self.assertEqual(state["metrics"]["hour_ist"], 23)
        self.assertEqual(state["metrics"]["minute_ist"], 0)
        self.assertEqual(state["metrics"]["month"], 11)
        from datetime import datetime

        generated = datetime.fromisoformat(
            state["generated_at_utc"].replace("Z", "+00:00"))
        # The stamp is today, not the preview date.
        self.assertEqual(
            generated.date(), datetime.now(generated.tzinfo).date())

    def test_state_json_is_sorted_and_newline_terminated(self):
        code, _, _ = self.run_cli(*self.generate_args("--preset", "calm"))
        self.assertEqual(code, 0)
        text = self.state_out.read_text(encoding="utf-8")
        self.assertTrue(text.endswith("\n"))
        self.assertEqual(list(json.loads(text)), sorted(json.loads(text)))

    def test_regeneration_overwrites(self):
        self.run_cli(*self.generate_args("--preset", "calm"))
        code, _, _ = self.run_cli(*self.generate_args("--preset", "storm"))
        self.assertEqual(code, 0)
        self.assertEqual(self.read_state()["label"], "storm")


class TestSeasonFestival(CliTestCase):
    """--season / --festival / --date preview overrides.

    The fakes' compute_state always returns season "winter" and no
    festival key, which is exactly the defensive case: the CLI must
    still produce the requested season/festival (as it must against
    the real living.state, which knows five seasons and festivals).
    """

    def test_season_override_sets_state_season(self):
        code, stdout, _ = self.run_cli(
            *self.generate_args("--preset", "busy", "--season", "spring")
        )
        self.assertEqual(code, 0)
        self.assertEqual(self.read_state()["season"], "spring")
        self.assertIn("season spring", stdout)

    def test_season_override_keeps_preset_simulated(self):
        code, _, _ = self.run_cli(
            *self.generate_args("--preset", "busy", "--season", "monsoon")
        )
        self.assertEqual(code, 0)
        self.assertIs(self.read_state()["simulated"], True)

    def test_every_season_is_accepted(self):
        for season in ("winter", "spring", "summer", "monsoon", "autumn"):
            with self.subTest(season=season):
                code, _, _ = self.run_cli(
                    *self.generate_args("--preset", "busy", "--season", season)
                )
                self.assertEqual(code, 0)
                self.assertEqual(self.read_state()["season"], season)

    def test_unknown_season_is_usage_error(self):
        code, _, _ = self.run_cli(
            *self.generate_args("--preset", "busy", "--season", "wet")
        )
        self.assertEqual(code, 2)
        self.assertFalse(self.out.exists())

    def test_festival_by_id_sets_festival_and_season(self):
        code, stdout, _ = self.run_cli(
            *self.generate_args("--preset", "busy", "--festival", "diwali")
        )
        self.assertEqual(code, 0)
        state = self.read_state()
        self.assertEqual(state["festival"]["id"], "diwali")
        self.assertEqual(state["festival"]["name"], "Diwali")
        self.assertEqual(state["festival"]["region"], "India")
        self.assertEqual(state["festival"]["date"], "2026-11-08")
        # Diwali's anchor is in November, so the season follows it.
        self.assertEqual(state["season"], "autumn")
        self.assertIn("festival Diwali", stdout)

    def test_festival_by_name_and_alias(self):
        for query in ("Diwali", "DIWALI", "Deepavali", "eid", "Eid al-Fitr"):
            with self.subTest(query=query):
                code, _, _ = self.run_cli(
                    *self.generate_args("--preset", "busy", "--festival", query)
                )
                self.assertEqual(code, 0)
                self.assertIn("festival", self.read_state())

    def test_unknown_festival_is_input_error_listing_known(self):
        code, _, stderr = self.run_cli(
            *self.generate_args("--preset", "busy", "--festival", "nonsense")
        )
        self.assertEqual(code, 2)
        self.assertIn("diwali", stderr)
        self.assertIn("unknown festival", stderr)
        self.assertFalse(self.out.exists())
        self.assertEqual(self.calls["fetch_activity"], [])

    def test_festivals_are_the_canonical_twenty(self):
        # The CLI keeps no separate table: FESTIVALS is the canonical
        # living/festivals.json table (20 entries, 2025-2027), so a
        # date fix in the JSON fixes the CLI, the state and the demo.
        from living.cli import FESTIVALS
        from living.festivals import load_festivals

        self.assertEqual(len(FESTIVALS), 20)
        self.assertEqual(
            [f["id"] for f in FESTIVALS],
            [f["id"] for f in load_festivals()],
        )
        ids = {f["id"] for f in FESTIVALS}
        for expected in (
            "pongal", "sakura", "baisakhi", "bihu", "hornbill",
            "lunar-new-year", "carnival", "oktoberfest",
        ):
            self.assertIn(expected, ids)
        # Slice C's hand-mirrored 9-festival draft is gone: no
        # Raksha Bandhan, no separate Makar Sankranti entry.
        self.assertNotIn("raksha-bandhan", ids)
        self.assertNotIn("makar-sankranti", ids)

    def test_explicit_festival_keeps_same_day_neighbour(self):
        # Baisakhi and Rongali Bihu share 14 Apr; an explicit
        # --festival bihu must stay Bihu, not swap to the
        # table-order winner a date lookup would return.
        code, _, _ = self.run_cli(
            *self.generate_args("--preset", "busy", "--festival", "bihu")
        )
        self.assertEqual(code, 0)
        state = self.read_state()
        self.assertEqual(state["festival"]["id"], "bihu")
        self.assertEqual(state["festival"]["name"], "Rongali Bihu")
        self.assertEqual(state["season"], "spring")

    def test_festival_never_fetches(self):
        code, _, _ = self.run_cli(
            *self.generate_args("--preset", "calm", "--festival", "holi")
        )
        self.assertEqual(code, 0)
        self.assertEqual(self.calls["fetch_activity"], [])

    def test_explicit_season_beats_festival_season(self):
        code, _, _ = self.run_cli(
            *self.generate_args(
                "--preset", "busy", "--festival", "diwali", "--season", "winter"
            )
        )
        self.assertEqual(code, 0)
        state = self.read_state()
        self.assertEqual(state["festival"]["id"], "diwali")
        self.assertEqual(state["season"], "winter")

    def test_date_sets_season_and_metrics_month(self):
        # 2026-04-20: spring, and no festival (Sakura ends 10 Apr,
        # Baisakhi/Songkran windows end 16/17 Apr).
        code, _, _ = self.run_cli(
            *self.generate_args("--preset", "busy", "--date", "2026-04-20")
        )
        self.assertEqual(code, 0)
        state = self.read_state()
        self.assertEqual(state["season"], "spring")
        self.assertEqual(state["metrics"]["month"], 4)
        self.assertNotIn("festival", state)
        # The preset's own month (7) is overridden by the preview date.
        self.assertEqual(self.calls["compute_state"][0]["month"], 4)

    def test_date_inside_festival_window_sets_festival(self):
        # Diwali anchor 2026-11-08; two days either side is in-window.
        for date in ("2026-11-06", "2026-11-08", "2026-11-10"):
            with self.subTest(date=date):
                code, _, _ = self.run_cli(
                    *self.generate_args("--preset", "busy", "--date", date)
                )
                self.assertEqual(code, 0)
                state = self.read_state()
                self.assertEqual(state["festival"]["id"], "diwali")
                self.assertEqual(state["season"], "autumn")

    def test_date_outside_festival_window_sets_no_festival(self):
        code, _, _ = self.run_cli(
            *self.generate_args("--preset", "busy", "--date", "2026-11-05")
        )
        self.assertEqual(code, 0)
        state = self.read_state()
        self.assertNotIn("festival", state)
        self.assertEqual(state["season"], "autumn")

    def test_overlapping_festival_windows_canonical_precedence(self):
        # Canonical precedence (living.festivals.active_festival): a
        # festival whose date range contains the day beats one that
        # only reaches it through the +/-2-day window; ties fall to
        # table order (India-first).
        cases = (
            # Baisakhi and Rongali Bihu share 14 Apr 2026; table
            # order (Baisakhi first) wins.
            ("2026-04-14", "baisakhi"),
            # 15 Apr: Songkran (13-15 Apr) is in range, which beats
            # Baisakhi/Bihu reaching only through their window.
            ("2026-04-15", "songkran"),
            # Lunar New Year (17 Feb) and Carnival (13-17 Feb) are
            # both in range on 17 Feb; Lunar New Year is earlier in
            # the table.
            ("2026-02-17", "lunar-new-year"),
            # Durga Puja (17-20 Oct) in range beats Oktoberfest's
            # window (ends 4 Oct + 2 days) — and on 22 Oct only the
            # Puja window still reaches.
            ("2026-10-19", "durga-puja"),
            ("2026-10-22", "durga-puja"),
        )
        for date, festival_id in cases:
            with self.subTest(date=date):
                code, _, _ = self.run_cli(
                    *self.generate_args("--preset", "busy", "--date", date)
                )
                self.assertEqual(code, 0)
                self.assertEqual(
                    self.read_state()["festival"]["id"], festival_id
                )

    def test_date_holi_and_2027_diwali(self):
        cases = (
            # Canonical Holi 2026 is 3 Mar; 4 Mar is inside its window.
            ("2026-03-04", "holi", "spring"),
            ("2027-10-29", "diwali", "autumn"),
            # The canonical table has Pongal (Tamil Nadu), not a
            # separate Makar Sankranti entry, on 14 Jan.
            ("2026-01-14", "pongal", "winter"),
            ("2026-12-25", "christmas", "winter"),
        )
        for date, festival_id, season in cases:
            with self.subTest(date=date):
                code, _, _ = self.run_cli(
                    *self.generate_args("--preset", "busy", "--date", date)
                )
                self.assertEqual(code, 0)
                state = self.read_state()
                self.assertEqual(state["festival"]["id"], festival_id)
                self.assertEqual(state["season"], season)

    def test_date_month_mapping_covers_five_seasons(self):
        cases = (
            ("2026-01-20", "winter"),
            ("2026-03-20", "spring"),  # Eid window: festival also set
            ("2026-05-20", "summer"),
            ("2026-08-20", "monsoon"),
            ("2026-10-20", "autumn"),  # Durga Puja window: festival also set
        )
        for date, season in cases:
            with self.subTest(date=date):
                code, _, _ = self.run_cli(
                    *self.generate_args("--preset", "busy", "--date", date)
                )
                self.assertEqual(code, 0)
                self.assertEqual(self.read_state()["season"], season)

    def test_explicit_festival_beats_date_festival(self):
        # 2026-11-08 is Diwali, but the explicit festival wins.
        code, _, _ = self.run_cli(
            *self.generate_args(
                "--preset", "busy", "--date", "2026-11-08",
                "--festival", "christmas",
            )
        )
        self.assertEqual(code, 0)
        state = self.read_state()
        self.assertEqual(state["festival"]["id"], "christmas")
        self.assertEqual(state["festival"]["date"], "2026-12-25")
        self.assertEqual(state["season"], "winter")

    def test_invalid_date_is_input_error(self):
        for bad in ("2026-13-01", "2026-11-8", "tomorrow", "08/11/2026", ""):
            with self.subTest(date=bad):
                # Fresh outputs per sub-case: an earlier passing case in
                # this loop must not leave files behind for a later one.
                self.out.unlink(missing_ok=True)
                self.state_out.unlink(missing_ok=True)
                code, _, stderr = self.run_cli(
                    *self.generate_args("--preset", "busy", "--date", bad)
                )
                self.assertEqual(code, 2)
                self.assertIn("--date", stderr)
                self.assertFalse(self.out.exists())

    def test_bad_date_fails_before_fetch(self):
        code, _, _ = self.run_cli(
            *self.generate_args("--fetch", "--date", "not-a-date")
        )
        self.assertEqual(code, 2)
        self.assertEqual(self.calls["fetch_activity"], [])

    def test_overrides_do_not_mark_fetched_data_simulated(self):
        code, _, _ = self.run_cli(
            *self.generate_args("--fetch", "--season", "winter")
        )
        self.assertEqual(code, 0)
        state = self.read_state()
        self.assertIs(state["simulated"], False)
        self.assertEqual(state["season"], "winter")

    def test_render_receives_overridden_state(self):
        code, _, _ = self.run_cli(
            *self.generate_args(
                "--preset", "busy", "--date", "2026-11-08",
            )
        )
        self.assertEqual(code, 0)
        rendered_state, _, _ = self.calls["render_svg"][0]
        written = self.read_state()
        for key in ("generated_at_utc", "generated_at_ist"):
            written.pop(key, None)
        self.assertEqual(rendered_state, written)
        self.assertEqual(rendered_state["festival"]["id"], "diwali")


class TestModuleEntryPoint(unittest.TestCase):
    """python -m living wiring, without needing the sibling slices."""

    def run_module(self, *argv):
        return subprocess.run(
            [sys.executable, "-m", "living", *argv],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=30,
        )

    def test_help_exits_zero(self):
        result = self.run_module("--help")
        self.assertEqual(result.returncode, 0)
        self.assertIn("generate", result.stdout)

    def test_no_command_exits_two(self):
        result = self.run_module()
        self.assertEqual(result.returncode, 2)


if __name__ == "__main__":
    unittest.main()
