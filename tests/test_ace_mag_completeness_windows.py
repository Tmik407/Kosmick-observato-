import datetime as dt
import unittest

from scripts.ace_mag_completeness_windows import select_windows

UTC = dt.timezone.utc


class MagWindowSelectionTests(unittest.TestCase):
    def test_selects_24h_windows_at_early_middle_and_late_coverage(self):
        start = dt.datetime(1997, 9, 2, 0, 0, 0, tzinfo=UTC)
        end = dt.datetime(2026, 9, 27, 23, 59, 48, tzinfo=UTC)
        windows = select_windows(start, end)
        self.assertEqual(set(windows), {"early", "middle", "late"})
        for window_start, window_end in windows.values():
            self.assertEqual(window_end - window_start, dt.timedelta(hours=24))
        self.assertEqual(windows["early"][0], start)
        self.assertEqual(windows["late"][1], end)
        midpoint = start + (end - start) / 2
        self.assertEqual(windows["middle"][0], midpoint - dt.timedelta(hours=12))

    def test_rejects_coverage_shorter_than_one_day(self):
        start = dt.datetime(2024, 1, 1, tzinfo=UTC)
        with self.assertRaises(ValueError):
            select_windows(start, start + dt.timedelta(hours=23))

    def test_rejects_reversed_coverage(self):
        start = dt.datetime(2024, 1, 2, tzinfo=UTC)
        with self.assertRaises(ValueError):
            select_windows(start, start)


if __name__ == "__main__":
    unittest.main()
