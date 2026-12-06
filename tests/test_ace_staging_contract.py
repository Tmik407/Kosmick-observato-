import unittest

from scripts.ace_staging_contract import build_staging_preview


def report(samples=None):
    return {
        "mode": "read-only dry-run; no files written",
        "archive_write_enabled": False,
        "results": [{
            "source_id": "ace-mag-level2",
            "dataset_id": "AC_H0_MFI",
            "parameter": "Magnitude",
            "doi": "https://doi.org/10.48322/e0dc-0h53",
            "units": "nT",
            "provider_quality_parameters_discovered": ["QUALITY_FLAG"],
            "provider_quality_status": "raw_values_fetched_not_interpreted",
            "sample_preview": samples if samples is not None else [
                {"timestamp_utc": "2026-09-27T23:59:32Z", "value": 4.2}
            ],
        }],
    }


class AceStagingContractTests(unittest.TestCase):
    def test_builds_provenance_rich_records_without_write_permission(self):
        result = build_staging_preview(report(), "2026-12-04T13:00:00Z")
        self.assertFalse(result["archive_write_enabled"])
        self.assertEqual(result["target"], "staging-only; no production archive destination")
        row = result["records"][0]
        self.assertEqual(row["provider"], "NASA GSFC SPDF / CDAWeb")
        self.assertEqual(row["source_id"], "ace-mag-level2")
        self.assertEqual(row["cadence_seconds"], 16)
        self.assertEqual(row["quality"]["provider_fields"], {})
        self.assertIn("preserved verbatim", row["quality"]["note"])
        self.assertIn("no pass/fail meaning inferred", row["quality"]["interpretation"])

    def test_preserves_raw_provider_quality_values_without_interpretation(self):
        raw_quality = {
            "QUALITY_FLAG": {
                "raw_value": "0",
                "units": "",
                "fill_value": "-1",
                "is_fill_value": False,
                "description": "Provider-supplied quality field",
            }
        }
        result = build_staging_preview(report([{
            "timestamp_utc": "2026-09-27T23:59:32Z",
            "value": 4.2,
            "provider_quality_fields": raw_quality,
        }]), "2026-12-04T13:00:00Z")
        quality = result["records"][0]["quality"]
        self.assertEqual(quality["provider_fields"], raw_quality)
        self.assertEqual(
            quality["interpretation"],
            "raw provider values preserved; no pass/fail meaning inferred",
        )

    def test_keeps_mag_and_swepam_as_separate_staging_sources(self):
        second = {
            "source_id": "ace-swepam-level2",
            "dataset_id": "AC_H0_SWE",
            "parameter": "Np",
            "doi": "https://doi.org/10.48322/tsfn-6v47",
            "units": "cm^-3",
            "provider_quality_parameters_discovered": [],
            "provider_quality_status": "not_exposed_as_named_parameter",
            "sample_preview": [
                {"timestamp_utc": "2024-07-09T23:58:56Z", "value": 3.1,
                 "provider_quality_fields": {}}
            ],
        }
        combined = report()
        combined["results"].append(second)
        result = build_staging_preview(combined, "2026-12-06T00:00:00Z")
        self.assertEqual(result["record_count"], 2)
        self.assertEqual(
            {row["source_id"] for row in result["records"]},
            {"ace-mag-level2", "ace-swepam-level2"},
        )
        self.assertEqual(
            {row["dataset_id"] for row in result["records"]},
            {"AC_H0_MFI", "AC_H0_SWE"},
        )
        self.assertFalse(result["archive_write_enabled"])
        self.assertEqual(result["target"], "staging-only; no production archive destination")

    def test_preserves_duplicate_and_conflicting_values(self):
        samples = [
            {"timestamp_utc": "2026-09-27T23:59:32Z", "value": 4.2},
            {"timestamp_utc": "2026-09-27T23:59:32Z", "value": 4.8},
        ]
        result = build_staging_preview(report(samples), "2026-12-04T13:00:00Z")
        self.assertEqual(result["record_count"], 2)
        self.assertEqual(result["duplicate_group_count"], 1)
        self.assertEqual(result["conflict_group_count"], 1)
        self.assertEqual(result["duplicate_groups"][0]["conflicting_values"], [4.2, 4.8])

    def test_rejects_non_dry_run_and_unknown_source(self):
        bad = report()
        bad["archive_write_enabled"] = True
        with self.assertRaises(ValueError):
            build_staging_preview(bad, "2026-12-04T13:00:00Z")
        bad = report()
        bad["results"][0]["source_id"] = "noaa-mag"
        result = build_staging_preview(bad, "2026-12-04T13:00:00Z")
        self.assertEqual(result["record_count"], 0)
        self.assertIn("unregistered ACE source", result["errors"][0]["error"])

    def test_rejects_naive_timestamp(self):
        with self.assertRaises(ValueError):
            build_staging_preview(report(), "2026-12-04T13:00:00")


if __name__ == "__main__":
    unittest.main()
