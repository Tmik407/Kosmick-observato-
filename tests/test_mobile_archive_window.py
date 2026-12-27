import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from build_mobile_archive_window import aggregate_records, bucket_time


class MobileArchiveWindowTests(unittest.TestCase):
    def test_bucket_time_uses_utc_five_minute_boundaries(self):
        self.assertEqual(bucket_time("2026-12-27T12:34:59Z"), "2026-12-27T12:30:00Z")

    def test_numeric_values_are_averaged_and_series_remain_separate(self):
        rows = [
            {"source": "intermagnet-hapi", "time_utc": "2026-12-27T12:31:00Z",
             "values": {"station": "NGK", "H": 100.0, "D": 2.0}},
            {"source": "intermagnet-hapi", "time_utc": "2026-12-27T12:34:00Z",
             "values": {"station": "NGK", "H": 110.0, "D": 4.0}},
            {"source": "intermagnet-hapi", "time_utc": "2026-12-27T12:33:00Z",
             "values": {"station": "BEL", "H": 200.0, "D": 6.0}},
        ]
        result = aggregate_records(rows)
        self.assertEqual(len(result), 2)
        ngk = next(row for row in result if row["values"]["station"] == "NGK")
        self.assertEqual(ngk["time_utc"], "2026-12-27T12:30:00Z")
        self.assertEqual(ngk["values"]["H"], 105.0)
        self.assertEqual(ngk["values"]["D"], 3.0)
        self.assertEqual(ngk["aggregation"], "mean_5min")

    def test_numeric_series_identifiers_are_not_averaged_together(self):
        rows = [
            {"source": "goes-xray", "time_utc": "2026-12-27T00:01:00Z",
             "values": {"satellite": 18, "energy": "0.05-0.4nm", "flux": 1.0}},
            {"source": "goes-xray", "time_utc": "2026-12-27T00:02:00Z",
             "values": {"satellite": 19, "energy": "0.05-0.4nm", "flux": 3.0}},
        ]
        result = aggregate_records(rows)
        self.assertEqual(len(result), 2)
        self.assertEqual({row["values"]["satellite"] for row in result}, {18, 19})

    def test_non_finite_and_sentinel_values_are_ignored(self):
        rows = [
            {"source": "test", "time_utc": "2026-12-27T00:00:00Z", "values": {"x": 1.0}},
            {"source": "test", "time_utc": "2026-12-27T00:01:00Z", "values": {"x": 99999}},
        ]
        result = aggregate_records(rows)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["values"]["x"], 1.0)


if __name__ == "__main__":
    unittest.main()
