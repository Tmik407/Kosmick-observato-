import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from build_solar_geomagnetic_correlation import association, build, collect_series, pearson


class SolarGeomagneticCorrelationTests(unittest.TestCase):
    def test_pearson_perfect_positive(self):
        self.assertEqual(pearson([1, 2, 3], [2, 4, 6]), 1.0)

    def test_collect_series_prefers_noaa_kp_at_same_timestamp(self):
        stamp = "2026-12-03T00:00:00Z"
        rows = [
            {"source": "gfz-kp", "time_utc": stamp, "values": {"Kp": 2.0}},
            {"source": "noaa-kp", "time_utc": stamp, "values": {"Kp": 3.0}},
            {"source": "noaa-wind", "time_utc": stamp, "values": {"proton_speed": 450}},
            {"source": "noaa-mag", "time_utc": stamp, "values": {"bz_gsm": -8.0}},
        ]
        wind, mag, kp, counts = collect_series(rows)
        self.assertEqual(kp[0][1], 3.0)
        self.assertEqual(counts["noaa-kp"], 1)
        self.assertEqual(len(wind), 1)
        self.assertEqual(len(mag), 1)

    def test_build_marks_dst_unavailable_and_respects_windows(self):
        stamp = "2026-12-03T00:00:00Z"
        rows = [
            {"source": "noaa-kp", "time_utc": stamp, "values": {"Kp": 4}},
            {"source": "noaa-wind", "time_utc": stamp, "values": {"proton_speed": 500}},
            {"source": "noaa-mag", "time_utc": stamp, "values": {"bz_gsm": -10}},
        ]
        flares = {"events": [{"event_id": "test", "peak_time_utc": stamp,
                              "peak_class": "C2.0", "peak_flux_w_m2": 2e-6}]}
        result = build(rows, {"total_days": 1, "total_samples": 3}, flares,
                       datetime(2026, 12, 3, tzinfo=timezone.utc))
        self.assertEqual(result["coverage"]["flare_events_analysed"], 1)
        self.assertEqual(result["events"][0]["windows"]["0-6h"]["kp_max"], 4)
        self.assertEqual(result["dst"]["state"], "not_available_in_archive")
        self.assertEqual(result["correlations"]["0-6h"]["flare_peak_flux_vs_kp_max"]["n"], 1)
        self.assertIsNone(result["correlations"]["0-6h"]["flare_peak_flux_vs_kp_max"]["pearson_r"])


if __name__ == "__main__":
    unittest.main()
