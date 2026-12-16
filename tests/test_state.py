"""Slice A tests: state mapping (contract rules) + offline fetch parsing."""

import copy
import os
import unittest
import urllib.parse
from datetime import datetime, timezone
from unittest import mock

from living.fetch import (
    FetchError,
    fetch_activity,
    latest_run_failed,
    parse_contributions,
    parse_search_count,
    public_repo_names,
)
from living.state import PRESETS, compute_state


def activity(**overrides):
    base = {
        "commits_7d": 0,
        "contributions_7d": 0,
        "merged_prs_7d": 0,
        "open_prs": 0,
        "failing_ci_repos": 0,
        "hour_ist": 12,
        "month": 6,
        "username": "GeltraxGT",
    }
    base.update(overrides)
    return base


class TestDefaultsAndShape(unittest.TestCase):
    def test_empty_activity_defaults(self):
        state = compute_state({})
        self.assertEqual(state["label"], "calm")
        self.assertEqual(state["energy"], 0.15)
        self.assertEqual(state["palette"], "night")  # hour 0
        self.assertEqual(state["season"], "winter")  # month 0 wraps to Dec
        self.assertFalse(state["storm"])
        self.assertFalse(state["simulated"])
        self.assertEqual(state["koi_count"], 3)
        self.assertEqual(state["koi_gather"], 0.0)
        self.assertEqual(state["bubble_density"], 0.0)
        self.assertEqual(
            state["metrics"],
            {
                "commits_7d": 0,
                "contributions_7d": 0,
                "merged_prs_7d": 0,
                "open_prs": 0,
                "failing_ci_repos": 0,
                "hour_ist": 0,
                "minute_ist": 0,
                "month": 12,
                "day_of_month": 0,
                "year": 0,
                "username": "",
            },
        )

    def test_state_keys_exact(self):
        self.assertEqual(
            set(compute_state(activity())),
            {
                "label", "energy", "whale_speed", "koi_count", "koi_gather",
                "bubble_density", "palette", "season", "festival",
                "festival_window", "storm", "metrics", "simulated",
                "minute_ist", "time_ist", "time_of_day",
            },
        )

    def test_metrics_echo_inputs(self):
        state = compute_state(activity(commits_7d=7, open_prs=2, hour_ist=9,
                                       month=10, username="someone"))
        self.assertEqual(state["metrics"]["commits_7d"], 7)
        self.assertEqual(state["metrics"]["open_prs"], 2)
        self.assertEqual(state["metrics"]["hour_ist"], 9)
        self.assertEqual(state["metrics"]["month"], 10)
        self.assertEqual(state["metrics"]["username"], "someone")

    def test_negative_counts_clamped_and_hour_wraps(self):
        state = compute_state(activity(commits_7d=-5, failing_ci_repos=-1,
                                       hour_ist=25, month=13))
        self.assertEqual(state["energy"], 0.15)
        self.assertFalse(state["storm"])
        self.assertEqual(state["metrics"]["hour_ist"], 1)
        self.assertEqual(state["metrics"]["month"], 1)

    def test_non_numeric_count_rejected(self):
        with self.assertRaises(ValueError):
            compute_state(activity(commits_7d="many"))


class TestEnergyAndLabels(unittest.TestCase):
    def test_energy_floor_and_saturation(self):
        self.assertEqual(compute_state(activity(commits_7d=0))["energy"], 0.15)
        self.assertEqual(compute_state(activity(commits_7d=60))["energy"], 1.0)
        self.assertEqual(compute_state(activity(commits_7d=600))["energy"], 1.0)

    def test_energy_monotonic_and_bounded(self):
        energies = [
            compute_state(activity(commits_7d=n))["energy"]
            for n in (0, 5, 15, 30, 45, 60, 90)
        ]
        self.assertEqual(energies, sorted(energies))
        self.assertTrue(all(0.0 <= e <= 1.0 for e in energies))

    def test_label_thresholds(self):
        cases = [(0, "calm"), (9, "calm"), (10, "active"), (29, "active"),
                 (30, "busy"), (120, "busy")]
        for commits, label in cases:
            with self.subTest(commits=commits):
                self.assertEqual(
                    compute_state(activity(commits_7d=commits))["label"], label
                )

    def test_storm_overrides_every_label(self):
        for commits in (0, 15, 60):
            with self.subTest(commits=commits):
                state = compute_state(
                    activity(commits_7d=commits, failing_ci_repos=1)
                )
                self.assertEqual(state["label"], "storm")
                self.assertTrue(state["storm"])

    def test_no_storm_without_failing_ci(self):
        state = compute_state(activity(commits_7d=60, failing_ci_repos=0))
        self.assertFalse(state["storm"])
        self.assertEqual(state["label"], "busy")

    def test_whale_speed_faster_with_energy(self):
        slow = compute_state(activity(commits_7d=0))["whale_speed"]
        fast = compute_state(activity(commits_7d=60))["whale_speed"]
        self.assertGreater(slow, fast)
        self.assertEqual(fast, 14.0)
        self.assertTrue(14.0 <= slow <= 48.0)


class TestKoiAndBubbles(unittest.TestCase):
    def test_koi_gather_from_merged_prs_saturates(self):
        self.assertEqual(compute_state(activity(merged_prs_7d=0))["koi_gather"], 0.0)
        self.assertEqual(compute_state(activity(merged_prs_7d=5))["koi_gather"], 1.0)
        self.assertEqual(compute_state(activity(merged_prs_7d=50))["koi_gather"], 1.0)
        mid = compute_state(activity(merged_prs_7d=2))["koi_gather"]
        self.assertTrue(0.0 < mid < 1.0)

    def test_koi_count_baseline_plus_open_prs_capped(self):
        self.assertEqual(compute_state(activity(open_prs=0))["koi_count"], 3)
        self.assertEqual(compute_state(activity(open_prs=4))["koi_count"], 7)
        self.assertEqual(compute_state(activity(open_prs=99))["koi_count"], 10)

    def test_bubble_density_from_contributions_saturates(self):
        self.assertEqual(
            compute_state(activity(contributions_7d=0))["bubble_density"], 0.0
        )
        self.assertEqual(
            compute_state(activity(contributions_7d=80))["bubble_density"], 1.0
        )
        self.assertEqual(
            compute_state(activity(contributions_7d=800))["bubble_density"], 1.0
        )


class TestPaletteAndSeason(unittest.TestCase):
    def test_palette_boundaries(self):
        cases = [
            (0, "night"), (4, "night"), (5, "dawn"), (8, "dawn"),
            (9, "day"), (16, "day"), (17, "dusk"), (19, "dusk"),
            (20, "night"), (23, "night"),
        ]
        for hour, palette in cases:
            with self.subTest(hour=hour):
                self.assertEqual(
                    compute_state(activity(hour_ist=hour))["palette"], palette
                )

    def test_season_india_mapping_all_months(self):
        # Five real seasons (contract amendment): spring Mar-Apr is real,
        # summer narrows to May-Jun.
        expected = {
            1: "winter", 2: "winter", 3: "spring", 4: "spring",
            5: "summer", 6: "summer", 7: "monsoon", 8: "monsoon",
            9: "monsoon", 10: "autumn", 11: "autumn", 12: "winter",
        }
        for month, season in expected.items():
            with self.subTest(month=month):
                self.assertEqual(
                    compute_state(activity(month=month))["season"], season
                )

    def test_all_five_seasons_used(self):
        seasons = {
            compute_state(activity(month=m))["season"] for m in range(1, 13)
        }
        self.assertEqual(
            seasons, {"winter", "spring", "summer", "monsoon", "autumn"}
        )


class TestTimeOfDayAndClock(unittest.TestCase):
    def test_phase_boundaries_are_minute_exact(self):
        # The task's boundary hours, with minutes: 8:59 is still dawn,
        # 9:00 is day; 19:59 is still dusk, 20:00 is night.
        cases = [
            (3, 0, "night"), (4, 59, "night"), (5, 0, "dawn"),
            (6, 0, "dawn"), (8, 59, "dawn"), (9, 0, "day"),
            (12, 0, "day"), (16, 59, "day"), (17, 0, "dusk"),
            (18, 30, "dusk"), (19, 39, "dusk"), (19, 59, "dusk"),
            (20, 0, "night"), (23, 0, "night"),
        ]
        for hour, minute, phase in cases:
            with self.subTest(hour=hour, minute=minute):
                state = compute_state(
                    activity(hour_ist=hour, minute_ist=minute)
                )
                self.assertEqual(state["time_of_day"], phase)
                self.assertEqual(state["palette"], phase)
                self.assertEqual(
                    state["time_ist"], f"{hour:02d}:{minute:02d}"
                )
                self.assertEqual(state["minute_ist"], minute)
                self.assertEqual(state["metrics"]["minute_ist"], minute)

    def test_minute_defaults_to_zero_and_wraps(self):
        self.assertEqual(compute_state(activity())["minute_ist"], 0)
        self.assertEqual(compute_state(activity())["time_ist"], "12:00")
        self.assertEqual(
            compute_state(activity(hour_ist=10, minute_ist=75))["minute_ist"],
            15,
        )
        self.assertEqual(
            compute_state(activity(hour_ist=10, minute_ist=75))["time_ist"],
            "10:15",
        )

    def test_time_of_day_does_not_change_other_keys(self):
        # The clock only adds time keys; activity mapping is untouched.
        plain = compute_state(activity(hour_ist=12))
        timed = compute_state(activity(hour_ist=12, minute_ist=45))
        for key in (
            "label", "energy", "whale_speed", "koi_count", "koi_gather",
            "bubble_density", "palette", "season", "storm", "simulated",
        ):
            self.assertEqual(plain[key], timed[key], key)


class TestFestivalInState(unittest.TestCase):
    def test_diwali_active_on_the_day(self):
        state = compute_state(activity(month=10, day_of_month=20, year=2025))
        self.assertEqual(state["festival"]["id"], "diwali")
        self.assertEqual(state["festival"]["particle"], "diyas")
        self.assertEqual(state["festival"]["date"], "2025-10-20")
        self.assertEqual(state["festival"]["year"], 2025)
        # Festival overrides the season for render, but state carries both.
        self.assertEqual(state["season"], "autumn")
        self.assertEqual(
            state["festival_window"],
            {"start": "2025-10-18", "end": "2025-10-22"},
        )

    def test_festival_window_boundaries(self):
        # +/-2 days around Diwali 2025-10-20.
        for day in (18, 19, 20, 21, 22):
            with self.subTest(day=day):
                state = compute_state(
                    activity(month=10, day_of_month=day, year=2025)
                )
                self.assertEqual(state["festival"]["id"], "diwali")
        for day in (17, 23):
            with self.subTest(day=day):
                state = compute_state(
                    activity(month=10, day_of_month=day, year=2025)
                )
                self.assertIsNone(state["festival"])
                self.assertIsNone(state["festival_window"])

    def test_multi_day_festival_window_spans_range(self):
        # Durga Puja 2025 runs Sep 28-Oct 2; window is start-2 .. end+2.
        state = compute_state(activity(month=9, day_of_month=28, year=2025))
        self.assertEqual(state["festival"]["id"], "durga-puja")
        self.assertEqual(
            state["festival_window"],
            {"start": "2025-09-26", "end": "2025-10-04"},
        )
        state = compute_state(activity(month=10, day_of_month=2, year=2025))
        self.assertEqual(state["festival"]["id"], "durga-puja")
        # Oct 4 is window-only for Durga Puja but in-range for
        # Oktoberfest (Sep 20-Oct 5): in-range beats window-only.
        state = compute_state(activity(month=10, day_of_month=4, year=2025))
        self.assertEqual(state["festival"]["id"], "oktoberfest")
        state = compute_state(activity(month=10, day_of_month=8, year=2025))
        self.assertIsNone(state["festival"])

    def test_no_day_or_no_year_means_no_festival(self):
        self.assertIsNone(compute_state(activity(month=10))["festival"])
        self.assertIsNone(
            compute_state(activity(month=10, day_of_month=20))["festival"]
        )
        self.assertIsNone(
            compute_state(activity(month=10, year=2025))["festival"]
        )
        self.assertIsNone(
            compute_state(activity(month=10, day_of_month=20, year=1999))[
                "festival"
            ]
        )

    def test_day_alias_and_metrics_echo(self):
        state = compute_state(activity(month=3, day=14, year=2025))
        self.assertEqual(state["festival"]["id"], "holi")
        self.assertEqual(state["metrics"]["day_of_month"], 14)
        self.assertEqual(state["metrics"]["year"], 2025)
        state = compute_state(
            activity(month=3, day_of_month=14, year=2025)
        )
        self.assertEqual(state["festival"]["id"], "holi")

    def test_invalid_day_is_not_a_festival(self):
        for day in (0, 32, -5):
            with self.subTest(day=day):
                state = compute_state(
                    activity(month=10, day_of_month=day, year=2025)
                )
                self.assertIsNone(state["festival"])
                self.assertEqual(state["metrics"]["day_of_month"], 0)

    def test_festival_does_not_change_other_keys(self):
        plain = compute_state(activity(month=10))
        festive = compute_state(activity(month=10, day_of_month=20, year=2025))
        for key in (
            "label", "energy", "whale_speed", "koi_count", "koi_gather",
            "bubble_density", "palette", "season", "storm", "simulated",
        ):
            self.assertEqual(plain[key], festive[key], key)


class TestPresetsAndDeterminism(unittest.TestCase):
    def test_preset_keys(self):
        self.assertEqual(set(PRESETS), {"calm", "busy", "storm", "night"})

    def test_presets_are_simulated(self):
        for name, preset in PRESETS.items():
            with self.subTest(preset=name):
                self.assertTrue(preset["simulated"])
                self.assertTrue(compute_state(preset)["simulated"])

    def test_preset_states_match_names(self):
        self.assertEqual(compute_state(PRESETS["calm"])["label"], "calm")
        self.assertEqual(compute_state(PRESETS["busy"])["label"], "busy")
        storm = compute_state(PRESETS["storm"])
        self.assertEqual(storm["label"], "storm")
        self.assertTrue(storm["storm"])
        self.assertEqual(compute_state(PRESETS["night"])["palette"], "night")

    def test_deterministic_and_input_not_mutated(self):
        source = activity(commits_7d=21, merged_prs_7d=3, contributions_7d=40)
        snapshot = copy.deepcopy(source)
        first = compute_state(source)
        second = compute_state(copy.deepcopy(source))
        self.assertEqual(first, second)
        self.assertEqual(source, snapshot)

    def test_presets_not_mutated_by_compute(self):
        snapshot = copy.deepcopy(PRESETS)
        for preset in PRESETS.values():
            compute_state(preset)
        self.assertEqual(PRESETS, snapshot)


# --------------------------------------------------------------------------
# Fetch parsing with a mocked transport (fully offline)
# --------------------------------------------------------------------------

GRAPHQL_PAYLOAD = {
    "data": {
        "user": {
            "contributionsCollection": {
                "totalCommitContributions": 17,
                "totalPullRequestContributions": 4,
                "totalIssueContributions": 2,
                "contributionCalendar": {
                    "totalContributions": 23,
                    "weeks": [
                        {"contributionDays": [
                            {"date": "2026-12-06", "contributionCount": 3},
                            {"date": "2026-12-07", "contributionCount": 5},
                        ]},
                        {"contributionDays": [
                            {"date": "2026-12-08", "contributionCount": 15},
                        ]},
                    ],
                },
            }
        }
    }
}


class TestFetchParsing(unittest.TestCase):
    def test_parse_contributions_calendar_sum(self):
        parsed = parse_contributions(GRAPHQL_PAYLOAD)
        self.assertEqual(parsed["commits_7d"], 17)
        self.assertEqual(parsed["contributions_7d"], 23)  # 3 + 5 + 15
        self.assertEqual(parsed["pull_request_contributions_7d"], 4)
        self.assertEqual(parsed["issue_contributions_7d"], 2)

    def test_parse_contributions_graphql_errors_raise(self):
        with self.assertRaises(FetchError):
            parse_contributions({"errors": [{"message": "Bad credentials"}]})

    def test_parse_contributions_missing_user_raises(self):
        with self.assertRaises(FetchError):
            parse_contributions({"data": {"user": None}})

    def test_parse_search_count(self):
        self.assertEqual(parse_search_count({"total_count": 9}), 9)
        with self.assertRaises(FetchError):
            parse_search_count({"items": []})

    def test_latest_run_failed(self):
        self.assertTrue(latest_run_failed(
            {"workflow_runs": [{"conclusion": "failure"}]}))
        self.assertFalse(latest_run_failed(
            {"workflow_runs": [{"conclusion": "success"}]}))
        self.assertFalse(latest_run_failed(
            {"workflow_runs": [{"conclusion": None, "status": "in_progress"}]}))
        self.assertFalse(latest_run_failed({"workflow_runs": []}))
        # Only the latest run decides, even if an older one failed.
        self.assertFalse(latest_run_failed({"workflow_runs": [
            {"conclusion": "success"}, {"conclusion": "failure"}]}))

    def test_public_repo_names_bounded_and_public_only(self):
        payload = (
            [{"full_name": "u/private", "private": True}]
            + [{"full_name": f"u/repo-{i}", "private": False}
               for i in range(20)]
        )
        names = public_repo_names(payload)
        self.assertEqual(len(names), 15)
        self.assertNotIn("u/private", names)
        with self.assertRaises(FetchError):
            public_repo_names({"message": "nope"})


class FakeTransport:
    """Records calls and serves canned payloads by URL shape."""

    def __init__(self, fail_on=None):
        self.calls = []
        self.fail_on = fail_on

    def __call__(self, method, url, headers, body):
        self.calls.append((method, url, headers, body))
        if self.fail_on and self.fail_on in url:
            raise FetchError("simulated network failure")
        if url.endswith("/graphql"):
            return GRAPHQL_PAYLOAD
        if "/search/issues" in url:
            query = urllib.parse.parse_qs(
                urllib.parse.urlparse(url).query)["q"][0]
            if "is:merged" in query:
                return {"total_count": 6}
            return {"total_count": 3}
        if "/users/" in url and url.split("?")[0].endswith("/repos"):
            return [
                {"full_name": "GeltraxGT/alpha", "private": False},
                {"full_name": "GeltraxGT/beta", "private": False},
                {"full_name": "GeltraxGT/gamma", "private": False},
            ]
        if "/repos/GeltraxGT/alpha/actions/runs" in url:
            return {"workflow_runs": [{"conclusion": "failure"}]}
        if "/actions/runs" in url:
            return {"workflow_runs": [{"conclusion": "success"}]}
        raise AssertionError(f"unexpected URL: {url}")


class TestFetchActivityMocked(unittest.TestCase):
    # 20:00 UTC on 12 Dec = 01:30 IST on 13 Dec (date rolls over in IST).
    NOW = datetime(2026, 12, 12, 20, 0, tzinfo=timezone.utc)

    def test_fetch_activity_end_to_end_offline(self):
        transport = FakeTransport()
        with mock.patch.dict(os.environ, {}, clear=True):
            result = fetch_activity(
                "GeltraxGT", token="test-token",
                transport=transport, now=self.NOW,
            )
        self.assertEqual(
            result,
            {
                "commits_7d": 17,
                "contributions_7d": 23,
                "merged_prs_7d": 6,
                "open_prs": 3,
                "failing_ci_repos": 1,
                "hour_ist": 1,
                "minute_ist": 30,
                "month": 12,
                "day_of_month": 13,
                "year": 2026,
                "username": "GeltraxGT",
                "simulated": False,
            },
        )
        # Result feeds compute_state directly; 1 failing repo => storm.
        self.assertEqual(compute_state(result)["label"], "storm")

    def test_fetch_requests_are_bounded_and_scoped(self):
        transport = FakeTransport()
        fetch_activity("GeltraxGT", token="test-token",
                       transport=transport, now=self.NOW)
        urls = [url for _, url, _, _ in transport.calls]
        repos_url = next(u for u in urls if "/users/" in u)
        self.assertIn("per_page=15", repos_url)
        self.assertIn("sort=pushed", repos_url)
        merged_url = next(u for u in urls if "is%3Amerged" in u)
        merged_q = urllib.parse.parse_qs(
            urllib.parse.urlparse(merged_url).query)["q"][0]
        self.assertIn("author:GeltraxGT", merged_q)
        self.assertIn("merged:>=2026-12-05", merged_q)  # 7 days before now
        graphql_body = next(b for m, _, _, b in transport.calls if m == "POST")
        self.assertEqual(graphql_body["variables"]["login"], "GeltraxGT")
        self.assertEqual(
            graphql_body["variables"]["from"], "2026-12-05T20:00:00Z")
        self.assertEqual(
            graphql_body["variables"]["to"], "2026-12-12T20:00:00Z")
        # Token travels in the header only, never in a URL or the result.
        for _, url, headers, _ in transport.calls:
            self.assertEqual(headers["Authorization"], "Bearer test-token")
            self.assertNotIn("test-token", url)

    def test_token_from_env(self):
        transport = FakeTransport()
        with mock.patch.dict(os.environ, {"GITHUB_TOKEN": "env-token"}):
            fetch_activity("GeltraxGT", transport=transport, now=self.NOW)
        self.assertEqual(
            transport.calls[0][2]["Authorization"], "Bearer env-token")

    def test_no_token_no_auth_header(self):
        transport = FakeTransport()
        with mock.patch.dict(os.environ, {}, clear=True):
            fetch_activity("GeltraxGT", transport=transport, now=self.NOW)
        self.assertNotIn("Authorization", transport.calls[0][2])

    def test_network_error_raises_never_fabricates(self):
        transport = FakeTransport(fail_on="/graphql")
        with self.assertRaises(FetchError):
            fetch_activity("GeltraxGT", transport=transport, now=self.NOW)

    def test_empty_username_rejected(self):
        with self.assertRaises(FetchError):
            fetch_activity("", transport=FakeTransport(), now=self.NOW)


if __name__ == "__main__":
    unittest.main()
