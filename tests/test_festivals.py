"""Slice A (festivals): table validity + lookup rules (contract)."""

import json
import unittest
from datetime import date
from pathlib import Path

from living.festivals import (
    PARTICLE_KINDS,
    TABLE_YEARS,
    active_festival,
    load_festivals,
)

TABLE_PATH = Path(__file__).resolve().parent.parent / "living" / "festivals.json"


def _synthetic(entries):
    """Build a minimal table from (id, start, end) triples."""
    table = []
    for fest_id, start, end in entries:
        dates = {year: {"start": start, "end": end} for year in TABLE_YEARS}
        table.append(
            {
                "id": fest_id,
                "name": fest_id,
                "region": "Test",
                "dates": dates,
                "approximate": False,
                "colours": ["#111111", "#222222", "#333333"],
                "particle": "confetti",
                "blurb": "synthetic",
            }
        )
    return table


class TestTableValid(unittest.TestCase):
    def test_json_parses_and_has_note(self):
        raw = json.loads(TABLE_PATH.read_text(encoding="utf-8"))
        self.assertIn("_note", raw)
        self.assertIn("festivals", raw)
        self.assertEqual(load_festivals(), raw["festivals"])

    def test_every_entry_covers_2025_2027(self):
        for entry in load_festivals():
            with self.subTest(festival=entry["id"]):
                self.assertEqual(set(entry["dates"]), set(TABLE_YEARS))

    def test_ids_unique_and_particles_valid(self):
        ids = [entry["id"] for entry in load_festivals()]
        self.assertEqual(len(ids), len(set(ids)))
        for entry in load_festivals():
            with self.subTest(festival=entry["id"]):
                self.assertIn(entry["particle"], PARTICLE_KINDS)
                self.assertEqual(len(entry["colours"]), 3)
                self.assertTrue(entry["blurb"])
                self.assertTrue(entry["region"])

    def test_spot_check_dates(self):
        by_id = {entry["id"]: entry for entry in load_festivals()}
        self.assertEqual(by_id["diwali"]["dates"]["2025"], "2025-10-20")
        self.assertEqual(by_id["diwali"]["dates"]["2026"], "2026-11-08")
        self.assertEqual(by_id["diwali"]["dates"]["2027"], "2027-10-29")
        self.assertEqual(by_id["holi"]["dates"], {
            "2025": "2025-03-14",
            "2026": "2026-03-03",
            "2027": "2027-03-22",
        })
        self.assertEqual(by_id["eid-al-fitr"]["dates"]["2027"], "2027-03-10")
        self.assertEqual(by_id["lunar-new-year"]["dates"]["2025"], "2025-01-29")
        self.assertEqual(by_id["pongal"]["dates"]["2026"], "2026-01-14")
        self.assertEqual(by_id["onam"]["dates"]["2025"], "2025-09-05")
        self.assertEqual(by_id["onam"]["dates"]["2026"], "2026-08-26")
        self.assertEqual(by_id["durga-puja"]["dates"]["2025"], {
            "start": "2025-09-28", "end": "2025-10-02",
        })
        self.assertEqual(by_id["thanksgiving"]["dates"]["2025"], "2025-11-27")
        self.assertEqual(by_id["thanksgiving"]["dates"]["2026"], "2026-11-26")
        self.assertEqual(by_id["thanksgiving"]["dates"]["2027"], "2027-11-25")
        self.assertEqual(by_id["hornbill"]["dates"]["2026"], {
            "start": "2026-12-01", "end": "2026-12-10",
        })

    def test_lunar_dates_flagged_approximate(self):
        by_id = {entry["id"]: entry for entry in load_festivals()}
        for fest_id in ("diwali", "holi", "eid-al-fitr", "lunar-new-year",
                        "ganesh-chaturthi", "durga-puja"):
            with self.subTest(festival=fest_id):
                self.assertTrue(by_id[fest_id]["approximate"], fest_id)
        for fest_id in ("christmas", "halloween", "bastille", "pongal",
                        "thanksgiving", "hornbill", "new-year"):
            with self.subTest(festival=fest_id):
                self.assertFalse(by_id[fest_id]["approximate"], fest_id)


class TestActiveFestival(unittest.TestCase):
    def test_single_day_active_plus_minus_two(self):
        for day, expected in (
            (18, "diwali"), (20, "diwali"), (22, "diwali"),
            (17, None), (23, None),
        ):
            with self.subTest(day=day):
                entry, window = active_festival(2025, 10, day)
                self.assertEqual(entry["id"] if entry else None, expected)
                if entry:
                    self.assertEqual(
                        window, {"start": "2025-10-18", "end": "2025-10-22"}
                    )
                    self.assertEqual(entry["date"], "2025-10-20")
                    self.assertEqual(entry["end"], "2025-10-20")
                else:
                    self.assertIsNone(window)

    def test_multi_day_range_window(self):
        entry, window = active_festival(2025, 10, 2)  # Durga Puja end day
        self.assertEqual(entry["id"], "durga-puja")
        self.assertEqual(entry["date"], "2025-09-28")
        self.assertEqual(entry["end"], "2025-10-02")
        self.assertEqual(window, {"start": "2025-09-26", "end": "2025-10-04"})
        self.assertEqual(active_festival(2025, 10, 5)[0]["id"], "oktoberfest")
        self.assertIsNone(active_festival(2025, 10, 8)[0])

    def test_quiet_day_is_none(self):
        self.assertEqual(active_festival(2025, 6, 15), (None, None))
        self.assertEqual(active_festival(2026, 2, 3), (None, None))

    def test_year_outside_table_is_none(self):
        self.assertEqual(active_festival(2030, 10, 20), (None, None))

    def test_invalid_date_is_none(self):
        self.assertEqual(active_festival(2025, 2, 30), (None, None))
        self.assertEqual(active_festival(2025, 13, 1), (None, None))
        self.assertEqual(active_festival(2025, 10, 0), (None, None))

    def test_entry_is_a_copy_not_the_table(self):
        entry, _ = active_festival(2025, 10, 20)
        entry["colours"].append("#000000")
        fresh, _ = active_festival(2025, 10, 20)
        self.assertEqual(len(fresh["colours"]), 3)


class TestPrecedence(unittest.TestCase):
    def test_in_range_beats_window_only(self):
        table = _synthetic([
            ("window-only", "2026-02-10", "2026-02-15"),
            ("in-range", "2026-02-17", "2026-02-17"),
        ])
        # 2026-02-17 is in-range for "in-range", window-only for
        # "window-only" (its window ends 2026-02-17).  Table order alone
        # would pick "window-only"; in-range precedence must win.
        entry, _ = active_festival(2026, 2, 17, festivals=table)
        self.assertEqual(entry["id"], "in-range")

    def test_table_order_wins_among_in_range(self):
        # Real overlap: Carnival 2026 runs Feb 13-17, Lunar New Year is
        # Feb 17 — both in range on the 17th; Lunar New Year is listed
        # first in the table and wins.
        entry, _ = active_festival(2026, 2, 17)
        self.assertEqual(entry["id"], "lunar-new-year")

    def test_table_order_breaks_exact_ties(self):
        # Baisakhi and Rongali Bihu share 14 April; Baisakhi is listed
        # first in the table and wins.
        entry, _ = active_festival(2025, 4, 14)
        self.assertEqual(entry["id"], "baisakhi")


if __name__ == "__main__":
    unittest.main()
