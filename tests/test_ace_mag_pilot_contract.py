import unittest

from scripts.ace_mag_pilot_contract import (
    PILOT_END, PILOT_START, inspect_batch, normalize_utc, observation_key,
    validate_pilot_record,
)


def record(**overrides):
    value = {
        "source_id": "ace-mag-level2",
        "provider": "NASA GSFC SPDF / CDAWeb",
        "dataset_id": "AC_H0_MFI",
        "dataset_doi": "https://doi.org/10.48322/e0dc-0h53",
        "parameter": "Magnitude",
        "value": 4.2,
        "units": "nT",
        "timestamp_utc": "2026-09-27T00:00:04Z",
        "nominal_cadence_seconds": 16,
        "retrieved_at_utc": "2026-12-07T10:00:00Z",
        "query_start_utc": PILOT_START,
        "query_end_utc": PILOT_END,
        "provider_metadata_fingerprint": "a" * 64,
        "quality": {"status": "not_exposed_by_hapi_pending_documentation", "raw_fields": {}},
        "ingest_contract_version": "1.0",
        "parser_version": "ace-mag-pilot-contract/1",
    }
    value.update(overrides)
    return value


class AceMagPilotContractTests(unittest.TestCase):
    def test_normalizes_equivalent_offsets_to_same_utc(self):
        self.assertEqual(
            normalize_utc("2026-09-27T02:00:04+02:00"),
            normalize_utc("2026-09-27T00:00:04Z"),
        )

    def test_builds_stable_identity_key_independent_of_value(self):
        first = record()
        second = record(value=9.9)
        self.assertEqual(observation_key(first), observation_key(second))
        self.assertEqual(validate_pilot_record(first)["timestamp_utc"], "2026-09-27T00:00:04.000000Z")

    def test_accepts_valid_record_in_memory_only(self):
        result = inspect_batch([record()])
        self.assertFalse(result["archive_write_enabled"])
        self.assertEqual(result["validated_count"], 1)
        self.assertEqual(result["errors"], [])

    def test_rejects_unknown_source_and_noaa_relabel(self):
        result = inspect_batch([record(source_id="noaa-mag")])
        self.assertEqual(result["validated_count"], 0)
        self.assertIn("source_id", result["errors"][0]["error"])

    def test_rejects_wrong_dataset_parameter_and_units(self):
        for field, value in (("dataset_id", "AC_H0_SWE"), ("parameter", "Np"), ("units", "G")):
            with self.subTest(field=field):
                with self.assertRaises(ValueError):
                    validate_pilot_record(record(**{field: value}))

    def test_rejects_naive_timestamp(self):
        with self.assertRaises(ValueError):
            validate_pilot_record(record(timestamp_utc="2026-09-27T00:00:04"))

    def test_rejects_timestamp_outside_exact_pilot_window(self):
        with self.assertRaises(ValueError):
            validate_pilot_record(record(timestamp_utc="2026-09-28T00:00:04Z"))

    def test_rejects_nonfinite_and_boolean_values(self):
        for value in (float("nan"), float("inf"), True, "4.2"):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    validate_pilot_record(record(value=value))

    def test_rejects_missing_or_invalid_provenance(self):
        for field, value in (("provider", ""), ("parser_version", None),
                             ("provider_metadata_fingerprint", "not-a-hash")):
            with self.subTest(field=field):
                with self.assertRaises(ValueError):
                    validate_pilot_record(record(**{field: value}))

    def test_requires_explicit_quality_state_without_inventing_pass(self):
        with self.assertRaises(ValueError):
            validate_pilot_record(record(quality={}))
        row = validate_pilot_record(record())
        self.assertEqual(row["quality"]["status"], "not_exposed_by_hapi_pending_documentation")

    def test_identical_replay_is_reported_not_silently_removed(self):
        result = inspect_batch([record(), record()])
        self.assertEqual(result["validated_count"], 2)
        self.assertEqual(result["identical_replay_group_count"], 1)
        self.assertEqual(result["conflict_group_count"], 0)

    def test_conflicting_value_is_reported_not_overwritten(self):
        result = inspect_batch([record(), record(value=8.8)])
        self.assertEqual(result["validated_count"], 2)
        self.assertEqual(result["conflict_group_count"], 1)
        self.assertEqual(result["duplicate_groups"][0]["kind"], "conflict")

    def test_query_bounds_must_match_exact_approved_window(self):
        with self.assertRaises(ValueError):
            validate_pilot_record(record(query_end_utc="2026-09-28T00:00:00Z"))


if __name__ == "__main__":
    unittest.main()
