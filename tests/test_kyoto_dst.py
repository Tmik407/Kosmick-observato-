import sys
import unittest
from datetime import datetime, timezone, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from collect_kyoto_dst import parse_hapi_json
from build_dst_storm_reconstruction import storms_from_dst, correlation, make_series


class KyotoDstTests(unittest.TestCase):
    def test_parse_hapi_json_uses_parameter_metadata_and_version(self):
        payload = {
            "status": {"code": 1200, "message": "OK"},
            "parameters": [
                {"name": "Time", "type": "isotime"},
                {"name": "dstValue", "type": "double", "units": "nT", "fill": 99999},
                {"name": "versionCode", "type": "integer"}
            ],
            "data": [
                ["2026-12-01T00:29:30Z", -45, 20],
                ["2026-12-01T01:29:30Z", 99999, 10]
            ]
        }
        rows = parse_hapi_json(payload)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["values"]["dst_nt"], -45)
        self.assertEqual(rows[0]["values"]["processing_level"], "final")
        self.assertIsNone(rows[1]["values"]["dst_nt"])
        self.assertEqual(rows[1]["values"]["processing_level"], "provisional")
        self.assertEqual(rows[0]["source"], "kyoto-dst")
    def test_dst_center_timestamp_aligns_to_utc_hour(self):
        rows = [
            {"source": "kyoto-dst", "time_utc": "2026-12-01T00:29:30Z", "values": {"dst_nt": -80}},
            {"source": "noaa-mag", "time_utc": "2026-12-01T00:01:00Z", "values": {"bz_gsm": -10}},
            {"source": "noaa-wind", "time_utc": "2026-12-01T00:02:00Z", "values": {"proton_speed": 450}},
        ]
        dst, bz, wind, kp = make_series({"kyoto-dst": [rows[0]], "noaa-mag": [rows[1]], "noaa-wind": [rows[2]]})
        hour = datetime(2026, 12, 1, tzinfo=timezone.utc)
        self.assertEqual(dst[hour], -80)
        self.assertEqual(bz[hour], -10)
        self.assertEqual(wind[hour], 450)


