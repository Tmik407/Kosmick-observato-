#!/usr/bin/env python3
"""Read-only live HAPI reconciliation for ACE MAG Magnitude and Q_FLAG.

The request is bounded to the proposed 24-hour pilot window. No files, database,
or archive records are written. A missing Q_FLAG is reported as an exposure gap,
not silently treated as a pass.
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
import urllib.parse
import urllib.request

BASE = "https://cdaweb.gsfc.nasa.gov/hapi"
DATASET = "AC_H0_MFI"
START = "2026-09-26T23:59:48Z"
END_INCLUSIVE = "2026-09-27T23:59:48Z"
END_EXCLUSIVE = "2026-09-27T23:59:48Z"
EXPECTED = 5400


def get_text(endpoint: str, params: dict) -> str:
    url = BASE + "/" + endpoint + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={
        "User-Agent": "X5-ACE-MAG-QFLAG-ReadOnly/1.0",
        "Accept": "application/json, text/csv",
    })
    with urllib.request.urlopen(req, timeout=45) as response:
        if response.status != 200:
            raise RuntimeError(f"HTTP {response.status} from CDAWeb")
        raw = response.read(8 * 1024 * 1024 + 1)
    if len(raw) > 8 * 1024 * 1024:
        raise ValueError("CDAWeb response exceeds 8 MiB safety limit")
    return raw.decode("utf-8-sig")


def parse_stamp(value: str) -> dt.datetime:
    stamp = dt.datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    if stamp.tzinfo is None:
        raise ValueError(f"Timezone-naive HAPI timestamp: {value!r}")
    return stamp.astimezone(dt.timezone.utc)


def parse_csv(body: str, parameter_names: list[str]) -> list[dict]:
    rows = list(csv.reader(io.StringIO(body)))
    if not rows:
        return []
    try:
        parse_stamp(rows[0][0])
        header = ["Time"] + parameter_names
        data = rows
    except (ValueError, IndexError):
        header = [item.strip().lstrip("#").strip() for item in rows[0]]
        data = rows[1:]
    if "Time" not in header:
        raise ValueError(f"Time column missing from CSV header: {header}")
    indexes = {name: header.index(name) for name in header}
    output = []
    for row in data:
        if len(row) < len(header):
            continue
        item = {"Time": parse_stamp(row[indexes["Time"]])}
        for name in parameter_names:
            item[name] = row[indexes[name]].strip()
        output.append(item)
    return output


def main() -> int:
    checked = dt.datetime.now(dt.timezone.utc)
    info = json.loads(get_text("info", {"id": DATASET}))
    if info.get("status", {}).get("code") != 1200:
        raise RuntimeError(f"Unexpected HAPI metadata status: {info.get('status')}")
    params = [p for p in info.get("parameters", []) if isinstance(p, dict)]
    by_name = {p.get("name"): p for p in params}
    if "Time" not in by_name or "Magnitude" not in by_name:
        raise RuntimeError(f"Required Time/Magnitude missing; keys={list(by_name)}")

    wanted = ["Magnitude"] + (["Q_FLAG"] if "Q_FLAG" in by_name else [])
    query = {
        "id": DATASET, "parameters": ",".join(wanted),
        "time.min": START, "time.max": END_EXCLUSIVE, "format": "csv",
    }
    body = get_text("data", query)
    records = parse_csv(body, wanted)
    if len(records) != EXPECTED:
        raise ValueError(f"Expected {EXPECTED} rows for the approved 24-hour/16-second pilot; received {len(records)}")
    start, end = parse_stamp(START), parse_stamp(END_INCLUSIVE)
    for record in records:
        if not start <= record["Time"] <= end:
            raise ValueError(f"Timestamp outside bounded pilot interval: {record['Time'].isoformat()}")

    mag_fill = by_name["Magnitude"].get("fill")
    valid_mag = []
    for record in records:
        raw = record["Magnitude"]
        try:
            value = float(raw)
        except ValueError:
            continue
        if mag_fill is not None and value == float(mag_fill):
            continue
        valid_mag.append(record)

    result = {
        "checked_at_utc": checked.isoformat().replace("+00:00", "Z"),
        "provider": "NASA GSFC SPDF / CDAWeb HAPI",
        "dataset_id": DATASET,
        "mode": "read-only bounded live validation; no archive writes",
        "pilot_window_start_utc": START,
        "pilot_window_end_inclusive_utc": END_INCLUSIVE,
        "hapi_time_max_utc": END_EXCLUSIVE,
        "metadata_parameter_names": list(by_name),
        "q_flag_exposed": "Q_FLAG" in by_name,
        "parameters_requested": wanted,
        "magnitude_units": by_name["Magnitude"].get("units"),
        "magnitude_fill": mag_fill,
        "q_flag_metadata": by_name.get("Q_FLAG"),
        "raw_rows": len(records),
        "numeric_nonfill_magnitude_rows": len(valid_mag),
        "expected_16s_rows": EXPECTED,
    }

    if "Q_FLAG" not in by_name:
        result["quality_reconciliation"] = "blocked_q_flag_not_exposed_in_live_hapi_info"
    else:
        qmeta = by_name["Q_FLAG"]
        qfill = qmeta.get("fill")
        aligned = []
        q_counts = {}
        q_missing = 0
        q_invalid = 0
        for record in records:
            raw = record["Q_FLAG"]
            if qfill is not None and raw == str(qfill):
                q_missing += 1
                continue
            try:
                code_float = float(raw)
                code = int(code_float)
                if code_float != code:
                    raise ValueError()
            except (TypeError, ValueError):
                q_invalid += 1
                continue
            q_counts[str(code)] = q_counts.get(str(code), 0) + 1
            aligned.append(record["Time"])
        mag_times = {r["Time"] for r in valid_mag}
        q_times = set(aligned)
        result.update({
            "q_flag_fill": qfill,
            "q_flag_counts_nonfill": q_counts,
            "q_flag_missing_or_fill_rows": q_missing,
            "q_flag_invalid_rows": q_invalid,
            "magnitude_timestamp_count": len(mag_times),
            "q_flag_timestamp_count": len(q_times),
            "magnitude_without_valid_q_flag": len(mag_times - q_times),
            "q_flag_without_valid_magnitude": len(q_times - mag_times),
            "timestamp_alignment_exact": mag_times == q_times,
            "quality_reconciliation": "aligned" if mag_times == q_times and not q_invalid else "alignment_or_value_review_required",
        })
    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
