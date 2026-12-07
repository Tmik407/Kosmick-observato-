import json
import tempfile
import unittest
from pathlib import Path
from scripts.archive_quality_audit import audit_archive

class ArchiveQualityAuditTests(unittest.TestCase):
    def test_detects_exact_duplicates_and_hourly_gaps(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            series = root / "timeseries"
            series.mkdir()
            rows = [
                {"source":"kyoto-dst","time_utc":"2026-12-01T00:00:00Z","values":{"dst":-10}},
                {"source":"kyoto-dst","time_utc":"2026-12-01T00:00:00Z","values":{"dst":-10}},
                {"source":"kyoto-dst","time_utc":"2026-12-01T02:00:00Z","values":{"dst":-12}},
            ]
            (series / "2026-12-01.json").write_text(json.dumps(rows), encoding="utf-8")
            (series / "index.json").write_text(json.dumps({
                "total_days":1,"total_samples":3,
                "days":[{"date":"2026-12-01","file":"2026-12-01.json"}]
            }), encoding="utf-8")
            report = audit_archive(root)
            metrics = report["sources"]["kyoto-dst"]
            self.assertEqual(metrics["exact_duplicate_samples"], 1)
            self.assertEqual(metrics["gap_count"], 1)
            self.assertEqual(metrics["missing_samples_estimate"], 1)
            self.assertEqual(report["state"], "warning")

    def test_unknown_cadence_is_not_scored_as_missing(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            series = root / "timeseries"
            series.mkdir()
            rows = [{"source":"custom-source","time_utc":"2026-12-01T00:00:00Z","values":{"x":1}}]
            (series / "2026-12-01.json").write_text(json.dumps(rows), encoding="utf-8")
            (series / "index.json").write_text(json.dumps({
                "total_days":1,"total_samples":1,
                "days":[{"date":"2026-12-01","file":"2026-12-01.json"}]
            }), encoding="utf-8")
            metrics = audit_archive(root)["sources"]["custom-source"]
            self.assertEqual(metrics["assessment"], "cadence_unknown")
            self.assertIsNone(metrics["missing_samples_estimate"])

    def test_noaa_spacecraft_are_audited_as_independent_series(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            series = root / "timeseries"
            series.mkdir()
            rows = [
                {"source":"noaa-mag","time_utc":"2026-12-01T00:00:00Z","values":{"source":"ACE","bt":1}},
                {"source":"noaa-mag","time_utc":"2026-12-01T00:00:00Z","values":{"source":"SOLAR1","bt":2}},
                {"source":"noaa-mag","time_utc":"2026-12-01T00:01:00Z","values":{"source":"ACE","bt":1.1}},
                {"source":"noaa-mag","time_utc":"2026-12-01T00:02:00Z","values":{"source":"SOLAR1","bt":2.1}},
            ]
            (series / "2026-12-01.json").write_text(json.dumps(rows), encoding="utf-8")
            (series / "index.json").write_text(json.dumps({
                "total_days":1,"total_samples":4,
                "days":[{"date":"2026-12-01","file":"2026-12-01.json"}]
            }), encoding="utf-8")
            report = audit_archive(root)
            self.assertEqual(report["sources"]["noaa-mag/ACE"]["gap_count"], 0)
            self.assertEqual(report["sources"]["noaa-mag/SOLAR1"]["gap_count"], 1)
            self.assertEqual(report["sources"]["noaa-mag/SOLAR1"]["missing_samples_estimate"], 1)

    def test_goes_energy_channels_are_independent_series(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            series = root / "timeseries"
            series.mkdir()
            rows = [
                {"source":"goes-xray","time_utc":"2026-12-01T00:00:00Z","values":{"satellite":18,"energy":"0.05-0.4nm","flux":1}},
                {"source":"goes-xray","time_utc":"2026-12-01T00:00:00Z","values":{"satellite":18,"energy":"0.1-0.8nm","flux":2}},
                {"source":"goes-xray","time_utc":"2026-12-01T00:01:00Z","values":{"satellite":18,"energy":"0.1-0.8nm","flux":3}},
            ]
            (series / "2026-12-01.json").write_text(json.dumps(rows), encoding="utf-8")
            (series / "index.json").write_text(json.dumps({
                "total_days":1,"total_samples":3,
                "days":[{"date":"2026-12-01","file":"2026-12-01.json"}]
            }), encoding="utf-8")
            report = audit_archive(root)
            self.assertIn("goes-xray/18/0.05-0.4nm", report["sources"])
            self.assertIn("goes-xray/18/0.1-0.8nm", report["sources"])

if __name__ == "__main__":
    unittest.main()
