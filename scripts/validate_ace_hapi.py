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
import errno
import io
import json
import time
import urllib.error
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
    # CDAWeb occasionally stalls during TLS setup. Retry only transient
    # transport failures; HTTP/data/schema errors remain immediate failures.
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=45) as response:
                if response.status != 200:
                    raise RuntimeError(f"HTTP {response.status}: {url}")
                raw = response.read(8 * 1024 * 1024 + 1)
            if len(raw) > 8 * 1024 * 1024:
                raise ValueError("CDAWeb response exceeds 8 MiB safety limit")
            return raw.decode("utf-8-sig")
        except (urllib.error.URLError, TimeoutError, OSError):
            if attempt == 2:
                raise
            time.sleep(2 ** (attempt + 1))
    raise RuntimeError("CDAWeb request failed after retries")


def is_transient_transport_error(exc: Exception) -> bool:
    """Identify connectivity/time-out failures separately from data/schema errors."""
    current = exc
    seen = set()
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        if isinstance(current, (TimeoutError, ConnectionError)):
            return True
        if isinstance(current, OSError) and current.errno in {
            errno.ETIMEDOUT, errno.ENETUNREACH, errno.EHOSTUNREACH,
            errno.ECONNRESET, errno.ECONNREFUSED,
        }:
            return True
        if isinstance(current, urllib.error.URLError):
            reason = current.reason
            if isinstance(reason, BaseException):
                current = reason
                continue
            if any(token in str(reason).lower() for token in (
                "timed out", "network is unreachable", "temporary failure",
                "name or service not known", "connection reset",
            )):
                return True
        current = getattr(current, "__cause__", None) or getattr(current, "__context__", None)
    return False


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
    window_start = max(start, stop - dt.timedelta(hours=24))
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
    parsed_csv = list(csv.reader(io.StringIO(body)))
    if not parsed_csv or any(len(row) < 2 for row in parsed_csv):
        raise ValueError(f"{dataset_id}: CSV response is empty or malformed: {body[:160]!r}")

    # CDAWeb's HAPI CSV endpoint may return headerless rows. HAPI defines
    # their column order from /info: Time first, then requested parameters.
    try:
        parse_time(parsed_csv[0][0])
        has_header = False
    except (ValueError, TypeError):
        has_header = True

    if has_header:
        headers = [h.strip().lstrip("#").strip() for h in parsed_csv[0]]
        time_index = next((i for i, h in enumerate(headers)
                           if h.lower() in ("time", "epoch")), None)
        value_index = next((i for i, h in enumerate(headers) if h == selected), None)
        data_rows = parsed_csv[1:]
        if time_index is None or value_index is None:
            raise ValueError(f"{dataset_id}: expected Time and {selected} columns; got {headers}")
    else:
        time_index, value_index, data_rows = 0, 1, parsed_csv

    rows = []
    for raw_row in data_rows:
        if max(time_index, value_index) >= len(raw_row):
            continue
        stamp_text = raw_row[time_index].strip()
        value_text = raw_row[value_index].strip()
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
            transient = is_transient_transport_error(exc)
            errors.append({"source_id": source_id, "dataset_id": config["id"],
                           "state": "temporarily_unavailable" if transient else "validation_error",
                           "retryable": transient, "error": f"{type(exc).__name__}: {exc}"})
    only_transient = bool(errors) and all(item.get("retryable") for item in errors)
    output = {"checked_at_utc": now.isoformat().replace("+00:00", "Z"),
              "provider": "NASA GSFC SPDF / CDAWeb HAPI",
              "mode": "read-only dry-run",
              "state": "deferred_network_unavailable" if only_transient else
                       ("validation_error" if errors else "validated"),
              "results": results, "errors": errors}
    print(json.dumps(output, ensure_ascii=False, indent=2))
    # Exit 2 means the check was safely deferred due only to transient network
    # unavailability. Exit 1 remains reserved for real validation/data errors.
    return 2 if only_transient else (1 if errors else 0)


if __name__ == "__main__":
    raise SystemExit(main())
