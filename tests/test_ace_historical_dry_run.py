import datetime as dt
import math
import unittest

from scripts.ace_historical_dry_run import (
    SOURCES, cadence_summary, classify_numeric_value, data_completeness_summary, duplicate_summary, finite_value, parse_utc, rejection_timeline_summary, resolve_window,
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

    def test_numeric_rejection_categories_are_distinct(self):
        self.assertEqual(classify_numeric_value("", "-1e31")[0], "empty_or_missing")
        self.assertEqual(classify_numeric_value("-1e31", "-1e31")[0], "declared_fill_value")
        self.assertEqual(classify_numeric_value("bad-token", "-1e31")[0], "non_numeric_token")
        self.assertEqual(classify_numeric_value("NaN", "-1e31")[0], "non_finite")
        self.assertEqual(classify_numeric_value("2.75", "-1e31"), ("valid", 2.75))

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
        self.assertEqual(summary["minimum_interval_seconds"], 16)
        self.assertEqual(summary["maximum_interval_seconds"], 48)
        self.assertEqual(summary["gap_count_over_1_5x_nominal"], 1)
        self.assertEqual(summary["intervals_over_1_5x_nominal"], 1)

    def test_rejection_timeline_groups_contiguous_fill_periods(self):
        t0 = dt.datetime(2024, 7, 9, tzinfo=dt.timezone.utc)
        rejected = [
            {"timestamp_utc": t0, "category": "declared_fill_value"},
            {"timestamp_utc": t0 + dt.timedelta(seconds=64), "category": "declared_fill_value"},
            {"timestamp_utc": t0 + dt.timedelta(seconds=128), "category": "declared_fill_value"},
            {"timestamp_utc": t0 + dt.timedelta(seconds=640), "category": "declared_fill_value"},
            {"timestamp_utc": t0 + dt.timedelta(seconds=704), "category": "non_numeric_token"},
        ]
        summary = rejection_timeline_summary(rejected, 64)
        self.assertEqual(summary["rejected_timestamp_count"], 5)
        self.assertEqual(summary["rejection_run_count"], 3)
        self.assertEqual(summary["longest_rejection_run"]["rows"], 3)
        self.assertEqual(summary["longest_rejection_run"]["span_seconds"], 128.0)

    def test_data_completeness_reports_fill_fraction_tail_gap_and_longest_run(self):
        end = dt.datetime(2024, 7, 9, 23, 59, 13, tzinfo=dt.timezone.utc)
        latest = dt.datetime(2024, 7, 9, 11, 47, 29, tzinfo=dt.timezone.utc)
        timeline = {
            "longest_rejection_run": {
                "category": "declared_fill_value",
                "first_timestamp_utc": "2024-07-09T03:22:57Z",
                "last_timestamp_utc": "2024-07-09T04:56:49Z",
                "rows": 89,
                "span_seconds": 5632.0,
            }
        }
        summary = data_completeness_summary(
            1350, 483, {"declared_fill_value": 867}, end, latest, timeline
        )
        self.assertEqual(summary["accepted_fraction_percent"], 35.78)
        self.assertEqual(summary["declared_fill_fraction_percent"], 64.22)
        self.assertEqual(summary["latest_accepted_to_requested_end_seconds"], 43904.0 )
        self.assertEqual(summary["longest_rejection_run"]["rows"], 89)

    def test_quality_flag_fields_are_requested_and_preserved_without_interpretation(self):
        import inspect
        from scripts import ace_historical_dry_run
        source = inspect.getsource(ace_historical_dry_run.preview_source)
        self.assertIn('"parameters": ",".join(requested_parameters)', source)
        self.assertIn('"provider_quality_fields": raw_quality', source)
        self.assertIn('"raw_values_fetched_not_interpreted"', source)

    def test_duplicate_summary_distinguishes_conflicts(self):
        t0 = dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc)
        t1 = t0 + dt.timedelta(seconds=16)
        records = [
            {"timestamp_utc": t0, "value": 2.0},
            {"timestamp_utc": t0, "value": 2.0},
            {"timestamp_utc": t1, "value": 3.0},
            {"timestamp_utc": t1, "value": 4.0},
        ]
        summary = duplicate_summary(records)
        self.assertEqual(summary["duplicate_timestamp_groups"], 2)
        self.assertEqual(summary["identical_duplicate_groups"], 1)
        self.assertEqual(summary["conflicting_duplicate_groups"], 1)


if __name__ == "__main__":
    unittest.main()
