#!/usr/bin/env python3
"""Compare twelve bounded, read-only ACE MAG Level-2 completeness windows."""
from __future__ import annotations

import datetime as dt
import json

try:
    from scripts.ace_historical_dry_run import SOURCES, hapi_info, parse_utc, preview_source
except ModuleNotFoundError:  # direct execution from scripts/
    from ace_historical_dry_run import SOURCES, hapi_info, parse_utc, preview_source

UTC = dt.timezone.utc
WINDOW = dt.timedelta(hours=24)
WINDOW_COUNT = 12
SOURCE_ID = "ace-mag-level2"


def select_windows(coverage_start: dt.datetime, coverage_end: dt.datetime) -> dict:
    """Select twelve evenly distributed, non-overlapping 24-hour windows, including both ends."""
    if coverage_end <= coverage_start:
        raise ValueError("provider coverage end must be later than start")
    span = coverage_end - coverage_start
    if span < WINDOW:
        raise ValueError("advertised coverage is shorter than the 24-hour diagnostic window")
    if span < WINDOW * WINDOW_COUNT:
        raise ValueError("advertised coverage is too short for twelve non-overlapping 24-hour windows")

    last_start = coverage_end - WINDOW
    available_start_span = last_start - coverage_start
    windows = {}
    for index in range(WINDOW_COUNT):
        offset = available_start_span * index / (WINDOW_COUNT - 1)
        start = coverage_start + offset
        end = start + WINDOW
        windows[f"window_{index + 1:02d}"] = (start, end)
    return windows


def compact_result(label: str, result: dict) -> dict:
    return {
        "period": label,
        "requested_start_utc": result["requested_start_utc"],
        "requested_end_utc": result["requested_end_utc"],
        "rows_seen": result["rows_seen"],
        "rows_accepted": result["rows_accepted"],
        "rows_rejected": result["rows_rejected"],
        "accepted_fraction_percent": result["data_completeness"]["accepted_fraction_percent"],
        "declared_fill_rows": result["data_completeness"]["declared_fill_rows"],
        "declared_fill_fraction_percent": result["data_completeness"]["declared_fill_fraction_percent"],
        "earliest_accepted_utc": result["earliest_accepted_utc"],
        "latest_accepted_utc": result["latest_accepted_utc"],
        "tail_gap_seconds": result["data_completeness"]["latest_accepted_to_requested_end_seconds"],
        "longest_rejection_run": result["data_completeness"]["longest_rejection_run"],
        "cadence": result["cadence"],
        "duplicates": result["duplicates"],
        "provider_quality_parameters_discovered": result["provider_quality_parameters_discovered"],
        "provider_quality_status": result["provider_quality_status"],
        "coverage_start_utc": result["coverage_start_utc"],
        "coverage_end_utc": result["coverage_end_utc"],
    }


def main() -> int:
    now = dt.datetime.now(UTC)
    config = SOURCES[SOURCE_ID]
    info = hapi_info(config["dataset_id"])
    if info.get("status", {}).get("code") != 1200:
        raise RuntimeError("CDAWeb returned an invalid HAPI metadata status")
    coverage_start = parse_utc(info["startDate"])
    coverage_end = parse_utc(info["stopDate"])
    windows = select_windows(coverage_start, coverage_end)
    results = []
    errors = []
    for label, (start, end) in windows.items():
        try:
            result = preview_source(SOURCE_ID, config, start, end, now)
            results.append(compact_result(label, result))
        except Exception as exc:
            errors.append({"period": label, "error": f"{type(exc).__name__}: {exc}"})
    report = {
        "checked_at_utc": now.isoformat().replace("+00:00", "Z"),
        "mode": "live CDAWeb HAPI; read-only; no files written",
        "source_id": SOURCE_ID,
        "dataset_id": config["dataset_id"],
        "parameter": config["parameter"],
        "nominal_cadence_seconds": config["cadence_seconds"],
        "advertised_coverage_start_utc": coverage_start.isoformat().replace("+00:00", "Z"),
        "advertised_coverage_end_utc": coverage_end.isoformat().replace("+00:00", "Z"),
        "window_hours": 24,
        "window_count": WINDOW_COUNT,
        "windows": results,
        "errors": errors,
        "archive_write_enabled": False,
        "interpretation": "twelve distributed diagnostic windows only; not a census or statistically representative estimate of every day; no interpolation or inferred observations",
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 1 if errors or len(results) != WINDOW_COUNT else 0


if __name__ == "__main__":
    raise SystemExit(main())
