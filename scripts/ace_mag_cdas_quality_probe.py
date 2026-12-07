#!/usr/bin/env python3
"""Read-only CDAWeb REST variable inventory and bounded MAG quality probe."""
from __future__ import annotations
import datetime as dt
import json
import urllib.error
import urllib.request
import tempfile
from pathlib import Path
import xml.etree.ElementTree as ET

BASE = "https://cdaweb.gsfc.nasa.gov/WS/cdasr/1/dataviews/sp_phys/datasets/AC_H0_MFI"
START = "20260926T235948Z"
END = "20260927T235948Z"
EXPECTED = 5400
WANTED = ["Magnitude", "Quality", "fraction_good", "N_vectors"]

def request(path: str, accept: str = "application/json") -> tuple[int, str]:
    req = urllib.request.Request(BASE + path, headers={"Accept": accept, "User-Agent": "X5-ACE-MAG-CDF-ReadOnly/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=60) as response:
            raw = response.read(16 * 1024 * 1024 + 1)
            if len(raw) > 16 * 1024 * 1024:
                raise ValueError("CDAWeb response exceeds 16 MiB limit")
            return response.status, raw.decode("utf-8-sig", errors="replace")
    except urllib.error.HTTPError as exc:
        body = exc.read(20000).decode("utf-8", errors="replace")
        return exc.code, body

def collect_names(value, out):
    if isinstance(value, dict):
        for k, v in value.items():
            if k.lower() in ("name", "id") and isinstance(v, str):
                out.add(v)
            collect_names(v, out)
    elif isinstance(value, list):
        for v in value:
            collect_names(v, out)

def main():
    checked = dt.datetime.now(dt.timezone.utc).isoformat().replace("+00:00", "Z")
    status, body = request("/variables")
    names = set()
    parsed_as = "unknown"
    if status == 200:
        try:
            obj = json.loads(body)
            collect_names(obj, names)
            parsed_as = "json"
        except json.JSONDecodeError:
            try:
                root = ET.fromstring(body)
                for el in root.iter():
                    for attr in ("Name", "name", "Id", "id"):
                        if el.attrib.get(attr):
                            names.add(el.attrib[attr])
                    if el.tag.split("}")[-1].lower() in ("name", "id") and el.text:
                        names.add(el.text.strip())
                parsed_as = "xml"
            except ET.ParseError:
                parsed_as = "unparsed"
    orig_status, orig_body = request(f"/orig_data/{START},{END}")
    orig_excerpt = orig_body[:12000]
    orig_urls = []
    if orig_status == 200:
        try:
            orig_obj = json.loads(orig_body)
            def collect_urls(value):
                if isinstance(value, dict):
                    for k, v in value.items():
                        if isinstance(v, str) and ("http://" in v or "https://" in v):
                            orig_urls.append(v)
                        collect_urls(v)
                elif isinstance(value, list):
                    for v in value:
                        collect_urls(v)
            collect_urls(orig_obj)
        except json.JSONDecodeError:
            pass
    selected = [v for v in WANTED if v in names]
    data_status = None
    data_rows = 0
    data_preview = []
    data_error = None
    if status == 200 and selected:
        data_status, data_body = request(f"/data/{START},{END}/" + ",".join(selected) + "?format=text", "text/plain")
        if data_status == 200:
            lines = [line.strip() for line in data_body.splitlines() if line.strip() and not line.lstrip().startswith("#")]
            data_rows = max(0, len(lines) - 1) if lines else 0
            data_preview = lines[:4]
        else:
            data_error = data_body[:2000]
    elif status != 200:
        data_error = body[:2000]
    result = {
        "checked_at_utc": checked,
        "provider": "NASA GSFC SPDF / CDAWeb REST",
        "dataset_id": "AC_H0_MFI",
        "mode": "read-only; bounded pilot; no archive writes",
        "pilot_window_start_utc": "2026-09-26T23:59:48Z",
        "pilot_window_end_utc": "2026-09-27T23:59:48Z",
        "variables_http_status": status,
        "metadata_format": parsed_as,
        "variable_names": sorted(names),
        "wanted_variable_presence": {v: v in names for v in WANTED},
        "selected_variables_for_data": selected,
        "original_data_http_status": orig_status,
        "original_data_urls": orig_urls[:20],
        "original_data_response_excerpt": orig_excerpt,\n        "original_cdf_file_inspection": cdf_file_inspection,
        "data_http_status": data_status,
        "data_rows_excluding_header": data_rows,
        "expected_rows": EXPECTED,
        "data_preview_first_four_lines": data_preview,
        "data_error_excerpt": data_error,
        "quality_reconciliation": (
            "blocked_cdas_variables_endpoint_failed" if status != 200 else
            "original_cdf_file_listing_retrieved_inspect_required" if orig_status == 200 and not cdf_file_inspection else
            "original_cdf_inspection_error" if cdf_file_inspection and "inspection_error" in cdf_file_inspection[0] else
            "original_cdf_quality_variables_present" if cdf_file_inspection and any(any(v in item.get("cdf_variables", []) for v in WANTED[1:]) for item in cdf_file_inspection) else
            "original_cdf_quality_variables_absent" if cdf_file_inspection else
            "blocked_original_data_endpoint_failed" if orig_status != 200 else
            "blocked_one_or_more_quality_variables_missing" if any(v not in names for v in WANTED) else
            "quality_variables_exposed_data_request_failed" if data_status != 200 else
            "quality_variables_exposed_check_row_count_and_values"
        ),
    }
    print(json.dumps(result, indent=2, ensure_ascii=False))
    if status != 200 or not selected:
        return 0
    if data_status != 200:
        return 0
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
