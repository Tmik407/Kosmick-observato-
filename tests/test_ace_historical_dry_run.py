import datetime as dt
import math
import unittest

from scripts.ace_historical_dry_run import (
    SOURCES, cadence_summary, finite_value, parse_utc, resolve_window,
)


class AceHistoricalDryRunTests(unittest.TestCase):
    def test_sources_are_isolated_and_cadences_are_distinct(self):
        self.assertEqual(SOURCES["ace-mag-level2"]["cadence_seconds"], 16)
        self.assertEqual(SOURCES["ace-swepam-level2"]["cadence_seconds"], 64)
        self.assertNotIn("noaa-mag", SOURCES)
        self.assertNotIn("noaa-wind", SOURCES)

    def test_timestamp_requires_timezone_and_preserves_instant(self):
        value = parse_utc("2026-09-27T23:59:32.125Z")
        self.assertEqual(value.microsecond, 125000)
        with self.assertRaises(ValueError):
            parse_utc("2026-09-27T23:59:32")

    def test_fill_nonfinite_and_bad_values_are_rejected(self):
        self.assertIsNone(finite_value("-1e31", "-1e31"))
        self.assertIsNone(finite_value("NaN"))
        self.assertIsNone(finite_value("Infinity"))
        self.assertIsNone(finite_value("not-a-number"))
        self.assertEqual(finite_value("3.5"), 3.5)

    def test_default_window_is_last_24_hours_and_explicit_range_is_bounded(self):
        end = dt.datetime(2026, 9, 27, tzinfo=dt.timezone.utc)
        start = dt.datetime(1997, 9, 2, tzinfo=dt.timezone.utc)
        actual_start, actual_end = resolve_window(start, end, None, None)
        self.assertEqual((actual_end - actual_start).total_seconds(), 86400)
        with self.assertRaises(ValueError):
            resolve_window(start, end, start, end)

    def test_duplicate_and_gap_counts(self):
        t0 = dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc)
        summary = cadence_summary([t0, t0, t0 + dt.timedelta(seconds=16),
                                   t0 + dt.timedelta(seconds=64)], 16)
        self.assertEqual(summary["duplicate_timestamp_count"], 1)
        self.assertEqual(summary["median_interval_seconds"], 32)
        self.assertEqual(summary["intervals_over_1_5x_nominal"], 1)


if __name__ == "__main__":
    unittest.main()
