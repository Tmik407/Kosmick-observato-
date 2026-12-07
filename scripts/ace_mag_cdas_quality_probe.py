#!/usr/bin/env python3
"""Read-only inventory and original CDF inspection for ACE MAG Level-2."""
from __future__ import annotations
import datetime as dt
import json
import tempfile
import urllib.error
import urllib.request
import numpy as np
from pathlib import Path
import xml.etree.ElementTree as ET

BASE = "https://cdaweb.gsfc.nasa.gov/WS/cdasr/1/dataviews/sp_phys/datasets/AC_H0_MFI"
START = "20260926T235948Z"
END = "20260927T235948Z"
WANTED = ["Magnitude", "Q_FLAG", "Quality", "fraction_good", "N_vectors"]

def request(url: str, accept: str = "application/json"):
    req = urllib.request.Request(url, headers={"Accept": accept, "User-Agent": "X5-ACE-MAG-CDF-ReadOnly/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=60) as response:
            raw = response.read(16 * 1024 * 1024 + 1)
            if len(raw) > 16 * 1024 * 1024:
                raise ValueError("CDAWeb response exceeds 16 MiB safety limit")
            return response.status, raw.decode("utf-8-sig", errors="replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read(20000).decode("utf-8", errors="replace")

def collect_names(value, out):
    if isinstance(value, dict):
        for key, item in value.items():
            if key.lower() in ("name", "id") and isinstance(item, str):
                out.add(item)
            collect_names(item, out)
    elif isinstance(value, list):
        for item in value:
            collect_names(item, out)

def main():
    checked = dt.datetime.now(dt.timezone.utc).isoformat().replace("+00:00", "Z")
    status, body = request(BASE + "/variables")
    names = set()
    parsed_as = "unknown"
    if status == 200:
        try:
            collect_names(json.loads(body), names)
            parsed_as = "json"
        except json.JSONDecodeError:
            try:
                root = ET.fromstring(body)
                for el in root.iter():
                    for attr in ("Name", "name", "Id", "id"):
                        if el.attrib.get(attr):
                            names.add(el.attrib[attr])
                parsed_as = "xml"
            except ET.ParseError:
                parsed_as = "unparsed"

    orig_status, orig_body = request(BASE + f"/orig_data/{START},{END}")
    orig_urls = []
    if orig_status == 200:
        try:
            for entry in json.loads(orig_body).get("FileDescription", []):
                if entry.get("Name", "").startswith("https://"):
                    orig_urls.append(entry["Name"])
        except (json.JSONDecodeError, AttributeError):
            pass

    cdf_inspection = []
    pilot_q_flags = []
    pilot_magnitudes = []
    pilot_epochs = []
    cdf_error = None
    if orig_urls:
        try:
            from cdflib import CDF
            with tempfile.TemporaryDirectory(prefix="ace-mag-cdf-") as tmp:
                for index, url in enumerate(orig_urls[:2]):
                    req = urllib.request.Request(url, headers={"User-Agent": "X5-ACE-MAG-CDF-ReadOnly/1.0"})
                    with urllib.request.urlopen(req, timeout=60) as response:
                        raw = response.read(8 * 1024 * 1024 + 1)
                    if len(raw) > 8 * 1024 * 1024:
                        raise ValueError("Original CDF exceeds 8 MiB safety limit")
                    file_path = Path(tmp) / f"source_{index}.cdf"
                    file_path.write_bytes(raw)
                    cdf = CDF(str(file_path))
                    info = cdf.cdf_info()
                    variables = list(info.zVariables or []) + list(info.rVariables or [])
                    epochs = cdf.varget("Epoch")
                    epoch_times = np.asarray(__import__("cdflib").cdfepoch.to_datetime(epochs), dtype="datetime64[ms]")
                    start_time = np.datetime64("2026-09-26T23:59:48", "ms")
                    end_time = np.datetime64("2026-09-27T23:59:48", "ms")
                    in_pilot = (epoch_times >= start_time) & (epoch_times < end_time)
                    pilot_epochs.extend(epoch_times[in_pilot].astype(str).tolist())
                    if "Q_FLAG" in variables:
                        pilot_q_flags.extend(np.asarray(cdf.varget("Q_FLAG")).reshape(-1)[in_pilot].astype(int).tolist())
                    if "Magnitude" in variables:
                        pilot_magnitudes.extend(np.asarray(cdf.varget("Magnitude")).reshape(-1)[in_pilot].astype(float).tolist())
                    summary = {}
                    for var in WANTED:
                        if var not in variables:
                            summary[var] = {"present": False}
                            continue
                        try:
                            values = cdf.varget(var)
                            flat = values.reshape(-1) if hasattr(values, "reshape") else list(values)
                            unique, counts = np.unique(values, return_counts=True)
                            try:
                                attributes = cdf.varattsget(var)
                            except Exception:
                                attributes = {}
                            summary[var] = {"present": True, "record_count": len(flat), "sample_values": [str(v) for v in flat[:6]], "value_counts": {str(k): int(v) for k, v in zip(unique[:50], counts[:50])}, "attributes": {k: str(v) for k, v in attributes.items()}}
                        except Exception as exc:
                            summary[var] = {"present": True, "read_error": str(exc)}
                    cdf_inspection.append({"url": url, "downloaded_bytes": len(raw), "variables": variables, "quality_variable_summary": summary, "pilot_window_rows": int(in_pilot.sum()), "pilot_window_first_epoch": str(epoch_times[in_pilot][0]) if in_pilot.any() else None, "pilot_window_last_epoch": str(epoch_times[in_pilot][-1]) if in_pilot.any() else None})

        except Exception as exc:
            cdf_error = f"{type(exc).__name__}: {exc}"

    q_counts = {str(int(k)): int(v) for k, v in zip(*np.unique(pilot_q_flags, return_counts=True))} if pilot_q_flags else {}
    mag_fill_count = sum(1 for v in pilot_magnitudes if v <= -1e30)
    pilot_epoch_deltas = np.diff(np.asarray(pilot_epochs, dtype="datetime64[ms]")).astype("timedelta64[ms]").astype(int) if len(pilot_epochs) > 1 else np.array([], dtype=int)
    result = {
        "checked_at_utc": checked,
        "provider": "NASA GSFC SPDF / CDAWeb REST + original CDF files",
        "dataset_id": "AC_H0_MFI",
        "mode": "read-only; bounded pilot; no archive writes",
        "pilot_window_start_utc": "2026-09-26T23:59:48Z",
        "pilot_window_end_exclusive_utc": "2026-09-27T23:59:48Z",
        "variables_http_status": status,
        "metadata_format": parsed_as,
        "published_variable_names": sorted(names),
        "wanted_variable_presence_in_cdas_catalogue": {v: v in names for v in WANTED},
        "original_data_http_status": orig_status,
        "original_data_urls": orig_urls,
        "original_cdf_inspection": cdf_inspection,
        "original_cdf_inspection_error": cdf_error,
        "pilot_window_combined_rows": len(pilot_epochs),
        "pilot_window_unique_epochs": len(set(pilot_epochs)),
        "pilot_window_q_flag_record_count": len(pilot_q_flags),
        "pilot_window_q_flag_value_counts": q_counts,
        "pilot_window_magnitude_record_count": len(pilot_magnitudes),
        "pilot_window_magnitude_fill_count": mag_fill_count,
        "pilot_window_median_cadence_ms": int(np.median(pilot_epoch_deltas)) if len(pilot_epoch_deltas) else None,
        "pilot_window_min_cadence_ms": int(np.min(pilot_epoch_deltas)) if len(pilot_epoch_deltas) else None,
        "pilot_window_max_cadence_ms": int(np.max(pilot_epoch_deltas)) if len(pilot_epoch_deltas) else None,
        "quality_reconciliation": (
            "blocked_cdas_variables_endpoint_failed" if status != 200 else
            "blocked_original_data_endpoint_failed" if orig_status != 200 else
            "blocked_original_cdf_download_or_parse_failed" if cdf_error else
            "original_cdf_quality_validation_passed" if cdf_inspection and len(pilot_epochs) == 5400 and len(set(pilot_epochs)) == 5400 and len(pilot_q_flags) == 5400 and set(q_counts) == {"0"} and len(pilot_magnitudes) == 5400 and mag_fill_count == 0 and len(pilot_epoch_deltas) == 5399 and np.all(pilot_epoch_deltas == 16000) else
            "original_cdf_quality_validation_failed_or_incomplete" if cdf_inspection else
            "blocked_no_original_cdf_files_returned"
        ),
    }
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
