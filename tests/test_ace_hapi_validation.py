import datetime as dt
import unittest

from scripts.validate_ace_hapi import parse_time, DATASETS, is_transient_transport_error
import urllib.error


class AceHapiValidationTests(unittest.TestCase):
    def test_dataset_registry_is_separate_and_has_expected_cadence_ids(self):
        self.assertEqual(DATASETS["ace-mag-level2"]["id"], "AC_H0_MFI")
        self.assertEqual(DATASETS["ace-swepam-level2"]["id"], "AC_H0_SWE")
        self.assertNotIn("noaa-mag", DATASETS)
        self.assertNotIn("noaa-wind", DATASETS)

    def test_parse_time_requires_explicit_timezone(self):
        parsed = parse_time("2026-12-04T12:00:00Z")
        self.assertEqual(parsed.tzinfo, dt.timezone.utc)
        with self.assertRaises(ValueError):
            parse_time("2026-12-04T12:00:00")

    def test_network_unreachable_is_classified_as_retryable(self):
        exc = urllib.error.URLError(OSError(101, "Network is unreachable"))
        self.assertTrue(is_transient_transport_error(exc))

    def test_ssl_timeout_is_classified_as_retryable(self):
        exc = urllib.error.URLError("The handshake operation timed out")
        self.assertTrue(is_transient_transport_error(exc))

    def test_schema_errors_are_not_classified_as_transient(self):
        self.assertFalse(is_transient_transport_error(ValueError("missing HAPI Time parameter")))


if __name__ == "__main__":
    unittest.main()
