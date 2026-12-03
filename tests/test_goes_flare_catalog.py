import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from build_goes_flare_catalog import build_catalog, detect_events, extract_long_channel, flare_class


class GoesFlareCatalogTests(unittest.TestCase):
    def sample(self, minute, flux, satellite="19", energy="0.1-0.8nm", contaminated=False):
        return {
            "source": "goes-xray",
            "time_utc": f"2026-12-03T00:{minute:02d}:00Z",
            "values": {"satellite": satellite, "energy": energy, "flux": flux,
                       "electron_contaminaton": contaminated},
        }

    def test_class_boundaries(self):
        self.assertEqual(flare_class(1e-5), "M")
        self.assertEqual(flare_class(1e-4), "X")
        self.assertEqual(flare_class(1e-6), "C")
        self.assertEqual(flare_class(1e-7), "B")

    def test_channel_and_electron_contamination_filter(self):
        rows = [self.sample(0, 2e-6), self.sample(1, 3e-6, energy="0.05-0.4nm"),
                self.sample(2, 4e-6, contaminated=True)]
        samples, meta = extract_long_channel(rows)
        self.assertEqual(len(samples), 1)
        self.assertEqual(meta["electron_contamination_rejected"], 1)

    def test_event_detection_and_short_gap_merge(self):
        samples = []
        for minute, flux in [(0, 1.1e-6), (1, 2.5e-6), (3, 1.2e-6),
                             (20, 1.1e-6), (21, 1.3e-6)]:
            samples.append({"time": datetime(2026, 12, 3, 0, minute, tzinfo=timezone.utc),
                            "flux": flux, "satellite": "19"})
        events = detect_events(samples)
        self.assertEqual(len(events), 2)
        self.assertEqual(events[0]["class_group"], "C")
        self.assertEqual(events[0]["peak_class"], "C2.5")
        self.assertEqual(events[0]["samples_above_c1"], 3)

    def test_no_events_below_threshold(self):
        samples = [{"time": datetime(2026, 12, 3, 0, 0, tzinfo=timezone.utc),
                    "flux": 9e-7, "satellite": "19"}]
        self.assertEqual(detect_events(samples), [])

    def test_build_catalog_summary(self):
        rows = [self.sample(0, 1.1e-6), self.sample(1, 2e-6)]
        catalog = build_catalog(rows, {"total_days": 1, "total_samples": 2},
                                datetime(2026, 12, 3, tzinfo=timezone.utc))
        self.assertEqual(catalog["summary"]["events_total"], 1)
        self.assertEqual(catalog["archive_coverage"]["clean_long_channel_samples"], 2)


if __name__ == "__main__":
    unittest.main()
