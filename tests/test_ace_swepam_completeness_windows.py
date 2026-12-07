import datetime as dt
import unittest

from scripts.ace_swepam_completeness_windows import select_windows

UTC = dt.timezone.utc


class SwepamWindowSelectionTests(unittest.TestCase):
    def test_selects_24h_windows_at_early_middle_and_late_coverage(self):
        start = dt.datetime(1998, 2, 4, 0, 0, 31, tzinfo=UTC)
        end = dt.datetime(2024, 7, 9, 23, 59, 13, tzinfo=UTC)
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


if __name__ == "__main__":
    unittest.main()
