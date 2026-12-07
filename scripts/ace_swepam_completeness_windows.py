#!/usr/bin/env python3
"""Compare three bounded, read-only SWEPAM Level-2 completeness windows."""
from __future__ import annotations

import datetime as dt
import json

try:
    from scripts.ace_historical_dry_run import (SOURCES, hapi_info, parse_utc, preview_source)
except ModuleNotFoundError:  # direct execution from scripts/
    from ace_historical_dry_run import (SOURCES, hapi_info, parse_utc, preview_source)

UTC = dt.timezone.utc
WINDOW = dt.timedelta(hours=24)
SOURCE_ID = "ace-swepam-level2"


def select_windows(coverage_start: dt.datetime, coverage_end: dt.datetime) -> dict:
    """Choose 24-hour windows at the advertised beginning, midpoint, and end."""
    if coverage_end <= coverage_start:
        raise ValueError("provider coverage end must be later than start")
    if coverage_end - coverage_start < WINDOW:
        raise ValueError("advertised coverage is shorter than the 24-hour diagnostic window")
    midpoint = coverage_start + (coverage_end - coverage_start) / 2
    return {
        "early": (coverage_start, coverage_start + WINDOW),
        "middle": (midpoint - WINDOW / 2, midpoint + WINDOW / 2),
        "late": (coverage_end - WINDOW, coverage_end),
    }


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
        "windows": results,
        "errors": errors,
        "archive_write_enabled": False,
        "interpretation": "three diagnostic windows only; no dataset-wide completeness inference; no interpolation or inferred observations",
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 1 if errors or len(results) != 3 else 0


if __name__ == "__main__":
    raise SystemExit(main())
