import datetime as dt
import unittest

from scripts.ace_mag_completeness_windows import WINDOW_COUNT, WINDOW, select_windows

UTC = dt.timezone.utc


class MagWindowSelectionTests(unittest.TestCase):
    def test_selects_twelve_evenly_distributed_non_overlapping_windows(self):
        start = dt.datetime(1997, 9, 2, 0, 0, 12, tzinfo=UTC)
        end = dt.datetime(2026, 9, 27, 23, 59, 48, tzinfo=UTC)
        windows = select_windows(start, end)
        self.assertEqual(len(windows), WINDOW_COUNT)
        values = list(windows.values())
        self.assertEqual(values[0][0], start)
        self.assertEqual(values[-1][1], end)
        for index, (window_start, window_end) in enumerate(values):
            self.assertEqual(window_end - window_start, WINDOW)
            if index:
                self.assertGreater(window_start, values[index - 1][1])
        offsets = [(values[i + 1][0] - values[i][0]).total_seconds()
                   for i in range(len(values) - 1)]
        self.assertTrue(max(offsets) - min(offsets) < 1)

    def test_rejects_coverage_shorter_than_twelve_non_overlapping_days(self):
        start = dt.datetime(2024, 1, 1, tzinfo=UTC)
        with self.assertRaises(ValueError):
            select_windows(start, start + dt.timedelta(days=11, hours=23))

    def test_rejects_reversed_coverage(self):
        start = dt.datetime(2024, 1, 2, tzinfo=UTC)
        with self.assertRaises(ValueError):
            select_windows(start, start)


if __name__ == "__main__":
    unittest.main()
