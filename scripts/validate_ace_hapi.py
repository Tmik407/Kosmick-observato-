#!/usr/bin/env python3
"""Read-only validation of NASA CDAWeb ACE Level-2 HAPI datasets.

This probe reads live metadata and a tiny sample from each dataset. It never
writes measurements to the X-5 archive. It deliberately reports stale dataset
coverage rather than treating historical data as real-time observations.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import io
import json
import urllib.parse
import urllib.request

BASE = "https://cdaweb.gsfc.nasa.gov/hapi"
UTC = dt.timezone.utc
DATASETS = {
    "ace-mag-level2": {"id": "AC_H0_MFI", "preferred": ["Magnitude", "BGSEc"]},
    "ace-swepam-level2": {"id": "AC_H0_SWE", "preferred": ["Np", "Vp", "Tp"]},
}


def request_text(url: str) -> str:
    req = urllib.request.Request(url, headers={
        "User-Agent": "X5-ACE-Level2-ReadOnly-Validator/1.0",
        "Accept": "application/json, text/csv, text/plain",
    })
    with urllib.request.urlopen(req, timeout=30) as response:
        if response.status != 200:
            raise RuntimeError(f"HTTP {response.status}: {url}")
        raw = response.read(8 * 1024 * 1024 + 1)
    if len(raw) > 8 * 1024 * 1024:
        raise ValueError("CDAWeb response exceeds 8 MiB safety limit")
    return raw.decode("utf-8-sig")


def parse_time(value: str) -> dt.datetime:
    parsed = dt.datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError(f"Timestamp has no timezone: {value!r}")
    return parsed.astimezone(UTC)


def fetch_info(dataset_id: str) -> dict:
    url = BASE + "/info?" + urllib.parse.urlencode({"id": dataset_id})
    info = json.loads(request_text(url))
    if info.get("status", {}).get("code") != 1200:
        raise RuntimeError(f"{dataset_id}: HAPI info status {info.get('status')}")
    if not isinstance(info.get("parameters"), list):
        raise ValueError(f"{dataset_id}: missing HAPI parameters")
    return info


def validate_dataset(source_id: str, config: dict, now: dt.datetime) -> dict:
    dataset_id = config["id"]
    info = fetch_info(dataset_id)
    params = info["parameters"]
    by_name = {item.get("name"): item for item in params if isinstance(item, dict)}
    time_param = by_name.get("Time")
    if not time_param or time_param.get("type") != "isotime":
        raise ValueError(f"{dataset_id}: missing UTC Time parameter")
    selected = next((name for name in config["preferred"] if name in by_name), None)
    if selected is None:
        raise ValueError(
            f"{dataset_id}: none of expected parameters {config['preferred']} present; "
            f"available={[name for name in by_name if name != 'Time']}"
        )

    start = parse_time(info["startDate"])
    stop = parse_time(info["stopDate"])
    if stop < start:
        raise ValueError(f"{dataset_id}: stopDate precedes startDate")
    # Read a tiny window ending at the dataset's advertised stop time.
    # This avoids requesting modern dates when the dataset itself is historical.
    window_start = max(start, stop - dt.timedelta(minutes=5))
    query = {
        "id": dataset_id,
        "time.min": window_start.isoformat(timespec="milliseconds").replace("+00:00", "Z"),
        "time.max": stop.isoformat(timespec="milliseconds").replace("+00:00", "Z"),
        "format": "csv",
        "parameters": selected,
    }
    data_url = BASE + "/data?" + urllib.parse.urlencode(query)
    body = request_text(data_url).strip()
    if not body:
        raise ValueError(f"{dataset_id}: empty CSV response")
    reader = csv.DictReader(io.StringIO(body))
    if not reader.fieldnames or len(reader.fieldnames) < 2:
        raise ValueError(f"{dataset_id}: CSV header is missing or malformed: {body[:160]!r}")
    normalized_headers = [h.strip().lstrip("#").strip() for h in reader.fieldnames]
    time_name = next((h for h in normalized_headers if h.lower() in ("time", "epoch")), None)
    value_name = next((h for h in normalized_headers if h == selected), None)
    if time_name is None or value_name is None:
        raise ValueError(f"{dataset_id}: expected Time and {selected} columns; got {reader.fieldnames}")

    rows = []
    for row in reader:
        cleaned = {str(k).strip().lstrip("#").strip(): v for k, v in row.items() if k}
        stamp_text = cleaned.get(time_name, "")
        value_text = cleaned.get(value_name, "")
        if not stamp_text:
            continue
        stamp = parse_time(stamp_text)
        if stamp < window_start - dt.timedelta(seconds=1) or stamp > stop + dt.timedelta(seconds=1):
            raise ValueError(f"{dataset_id}: sample timestamp outside requested window: {stamp_text}")
        try:
            numeric = float(value_text)
        except (TypeError, ValueError):
            continue
        fill = by_name[selected].get("fill")
        if fill is not None:
            try:
                if numeric == float(fill):
                    continue
            except (TypeError, ValueError):
                pass
        rows.append((stamp, numeric))

    age_days = max(0, (now - stop).total_seconds() / 86400)
    return {
        "source_id": source_id,
        "dataset_id": dataset_id,
        "state": "sample_available" if rows else "metadata_ok_no_numeric_sample",
        "dataset_start_utc": start.isoformat().replace("+00:00", "Z"),
        "dataset_stop_utc": stop.isoformat().replace("+00:00", "Z"),
        "coverage_age_days": round(age_days, 2),
        "realtime_eligible": age_days <= 2,
        "sample_window_start_utc": window_start.isoformat().replace("+00:00", "Z"),
        "sample_window_end_utc": stop.isoformat().replace("+00:00", "Z"),
        "parameter_checked": selected,
        "parameter_units": by_name[selected].get("units"),
        "parameter_fill_value": by_name[selected].get("fill"),
        "csv_rows_with_numeric_values": len(rows),
        "latest_sample_utc": rows[-1][0].isoformat().replace("+00:00", "Z") if rows else None,
        "latest_sample_value": rows[-1][1] if rows else None,
        "mode": "read-only; no archive writes",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="Print machine-readable JSON only")
    args = parser.parse_args()
    now = dt.datetime.now(UTC)
    results = []
    errors = []
    for source_id, config in DATASETS.items():
        try:
            results.append(validate_dataset(source_id, config, now))
        except Exception as exc:
            errors.append({"source_id": source_id, "dataset_id": config["id"],
                           "state": "validation_error", "error": f"{type(exc).__name__}: {exc}"})
    output = {"checked_at_utc": now.isoformat().replace("+00:00", "Z"),
              "provider": "NASA GSFC SPDF / CDAWeb HAPI",
              "mode": "read-only dry-run", "results": results, "errors": errors}
    print(json.dumps(output, ensure_ascii=False, indent=2))
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
