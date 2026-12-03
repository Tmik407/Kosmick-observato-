import sys
import unittest
from datetime import datetime, timezone, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from collect_kyoto_dst import parse_hapi_csv
from build_dst_storm_reconstruction import storms_from_dst, correlation


class KyotoDstTests(unittest.TestCase):
    def test_parse_hapi_csv_by_header_not_column_order(self):
        rows = parse_hapi_csv("Time, Dst\n2026-12-01T00:00:00Z,-45\n2026-12-01T01:00:00Z,NaN\n")
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["values"]["dst_nt"], -45)
        self.assertIsNone(rows[1]["values"]["dst_nt"])
        self.assertEqual(rows[0]["source"], "kyoto-dst")

    def test_storm_groups_and_classifies(self):
        t = datetime(2026, 12, 1, tzinfo=timezone.utc)
        data = {t: -40, t+timedelta(hours=1): -65, t+timedelta(hours=2): -120,
                t+timedelta(hours=3): -85, t+timedelta(hours=8): -20}
        storms = storms_from_dst(data)
        self.assertEqual(len(storms), 1)
        self.assertEqual(storms[0]["minimum_dst_nt"], -120)
        self.assertEqual(storms[0]["level"], "Silná")

    def test_correlation_requires_three_pairs(self):
        from build_dst_storm_reconstruction import pearson
        self.assertIsNone(pearson([1, 2], [2, 4]))
        self.assertEqual(pearson([1, 2, 3], [2, 4, 6]), 1.0)


if __name__ == "__main__":
    unittest.main()
