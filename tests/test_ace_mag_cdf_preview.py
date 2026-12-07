import unittest
import numpy as np
from scripts.ace_mag_cdf_preview import validate_records

def row(epoch="2026-09-27T00:00:04", magnitude=4.2, q_flag=0):
    return {"epoch": np.datetime64(epoch, "ms"), "magnitude": magnitude, "q_flag": q_flag}

class AceMagCdfPreviewTests(unittest.TestCase):
    def test_good_record_has_source_and_quality_provenance(self):
        result = validate_records([row()])
        self.assertEqual(result["accepted_good_records"], 1)
        self.assertEqual(result["preview_records"][0]["quality"]["field"], "Q_FLAG")
        self.assertEqual(result["preview_records"][0]["dataset_id"], "AC_H0_MFI")
        self.assertFalse(result["archive_write_enabled"])

    def test_rejects_nonzero_and_fill_quality_flags(self):
        result = validate_records([row(q_flag=1), row(q_flag=2), row(q_flag=-2147483648)])
        self.assertEqual(result["rejected_counts"]["q_flag_nonzero_or_fill"], 3)

    def test_rejects_magnitude_fill_and_nonfinite(self):
        result = validate_records([row(magnitude=-1e31), row(magnitude=-999.9), row(magnitude=float("nan"))])
        self.assertEqual(result["rejected_counts"]["magnitude_fill_or_nonfinite"], 3)

    def test_half_open_window_excludes_end_boundary(self):
        result = validate_records([row(epoch="2026-09-26T23:59:48"), row(epoch="2026-09-27T23:59:48")])
        self.assertEqual(result["accepted_good_records"], 1)
        self.assertEqual(result["rejected_counts"]["outside_window"], 1)

    def test_duplicates_are_reported_as_identical_or_conflicting(self):
        same = validate_records([row(), row()])
        self.assertEqual(same["duplicate_groups"][0]["kind"], "identical_duplicate")
        conflict = validate_records([row(), row(magnitude=9.1)])
        self.assertEqual(conflict["duplicate_groups"][0]["kind"], "conflict")

    def test_rejects_boolean_flags_and_values(self):
        result = validate_records([row(q_flag=True), row(magnitude=True)])
        self.assertEqual(result["accepted_good_records"], 0)

if __name__ == "__main__":
    unittest.main()
