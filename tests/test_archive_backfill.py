import json
import tempfile
import unittest
from pathlib import Path

from scripts.backfill_global_space_archive import (
    missing_days, missing_intervals, normalize_gfz, normalize_noaa, apply_plan, sample_key
)


class ArchiveBackfillTests(unittest.TestCase):
    def test_missing_calendar_days_between_observations(self):
        rows = [
            {"time_utc": "2026-11-28T23:59:00Z"},
            {"time_utc": "2026-12-02T00:01:00Z"},
        ]
        self.assertEqual(missing_days(rows), ["2026-11-29", "2026-11-30", "2026-12-01"])

    def test_detects_gaps_inside_existing_day(self):
        rows = [
            {"time_utc": "2026-12-01T00:00:00Z"},
            {"time_utc": "2026-12-01T00:03:00Z"},
            {"time_utc": "2026-12-01T00:06:00Z"},
        ]
        gaps = missing_intervals(rows, 60)
        self.assertEqual(len(gaps), 2)
        self.assertEqual(gaps[0]["start"].isoformat(), "2026-12-01T00:01:00+00:00")
        self.assertEqual(gaps[0]["end"].isoformat(), "2026-12-01T00:02:00+00:00")

    def test_noaa_nested_object_array_normalization(self):
        payload = {"metadata": {"provider": "NOAA"},
                   "data": [{"time_tag": "2026-12-01T00:02:00Z",
                             "bx_gsm": -1.2, "bz_gsm": 2.4}]}
        rows = normalize_noaa(payload, "noaa-mag")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["values"]["bx_gsm"], -1.2)

    def test_noaa_header_table_normalization(self):
        payload = [
            ["time_tag", "bx_gsm", "by_gsm"],
            ["2026-11-29 00:01:00.000", "1.2", "-3.4"],
        ]
        rows = normalize_noaa(payload, "noaa-mag")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["source"], "noaa-mag")
        self.assertEqual(rows[0]["values"]["bx_gsm"], "1.2")

    def test_noaa_object_array_normalization(self):
        payload = [
            {"time_tag": "2026-11-29T00:01:00.000Z", "bx_gsm": 1.2, "by_gsm": -3.4},
            {"time_tag": "2026-11-29T00:02:00.000Z", "bx_gsm": 1.3, "by_gsm": -3.5},
        ]
        rows = normalize_noaa(payload, "noaa-mag")
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["time_utc"], "2026-11-29T00:01:00Z")
        self.assertEqual(rows[0]["values"]["bx_gsm"], 1.2)

    def test_gfz_parallel_arrays_normalization(self):
        payload = {
            "datetime": ["2026-11-29T00:00:00Z"],
            "Kp": [3.0],
            "status": ["now"],
        }
        rows = normalize_gfz(payload)
        self.assertEqual(rows[0]["source"], "gfz-kp")
        self.assertEqual(rows[0]["values"], {"Kp": 3.0})
        self.assertEqual(rows[1]["values"], {"status": "now"})

    def test_apply_appends_without_replacing_existing(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            archive = root / "timeseries"
            archive.mkdir()
            existing = [{"source": "noaa-mag", "time_utc": "2026-11-29T00:00:00Z",
                         "values": {"bx": "1"}}]
            (archive / "2026-11-29.json").write_text(json.dumps(existing), encoding="utf-8")
            (archive / "index.json").write_text(json.dumps({
                "schema_version": "1.0", "days": [], "total_days": 0, "total_samples": 0
            }), encoding="utf-8")
            (root / "latest-status.json").write_text(json.dumps({
                "timeseries_archive": {"total_days": 0, "total_samples": 0}
            }), encoding="utf-8")
            new = {"source": "noaa-mag", "time_utc": "2026-11-29T00:01:00Z",
                   "values": {"bx": "2"}}
            plan = {"noaa-mag": {"samples": [existing[0], new]}}
            added = apply_plan(root, plan)
            rows = json.loads((archive / "2026-11-29.json").read_text(encoding="utf-8"))
            self.assertEqual(added, 1)
            self.assertEqual(len(rows), 2)
            self.assertIn(sample_key(existing[0]), {sample_key(row) for row in rows})
            index = json.loads((archive / "index.json").read_text(encoding="utf-8"))
            self.assertEqual(index["total_samples"], 2)
            status = json.loads((root / "latest-status.json").read_text(encoding="utf-8"))
            self.assertEqual(status["timeseries_archive"]["total_days"], 1)
            self.assertEqual(status["timeseries_archive"]["total_samples"], 2)
            self.assertEqual(status["timeseries_archive"]["historical_backfill_samples_added"], 1)

    def test_missing_intervals_separate_noaa_spacecraft(self):
        rows = [
            {"source":"noaa-mag","time_utc":"2026-12-01T00:00:00Z","values":{"source":"ACE","bt":1}},
            {"source":"noaa-mag","time_utc":"2026-12-01T00:00:00Z","values":{"source":"SOLAR1","bt":2}},
            {"source":"noaa-mag","time_utc":"2026-12-01T00:01:00Z","values":{"source":"ACE","bt":1.1}},
            {"source":"noaa-mag","time_utc":"2026-12-01T00:02:00Z","values":{"source":"SOLAR1","bt":2.1}},
        ]
        gaps = missing_intervals(rows, 60)
        self.assertEqual(len(gaps), 1)
        self.assertEqual(gaps[0]["series"], "noaa-mag/SOLAR1")
        self.assertEqual(gaps[0]["start"].isoformat(), "2026-12-01T00:01:00+00:00")

    def test_missing_intervals_separate_goes_energy_channels(self):
        rows = [
            {"source":"goes-xray","time_utc":"2026-12-01T00:00:00Z","values":{"satellite":18,"energy":"0.05-0.4nm"}},
            {"source":"goes-xray","time_utc":"2026-12-01T00:00:00Z","values":{"satellite":18,"energy":"0.1-0.8nm"}},
            {"source":"goes-xray","time_utc":"2026-12-01T00:01:00Z","values":{"satellite":18,"energy":"0.1-0.8nm"}},
        ]
        gaps = missing_intervals(rows, 60)
        self.assertEqual(gaps, [])


if __name__ == "__main__":
    unittest.main()
