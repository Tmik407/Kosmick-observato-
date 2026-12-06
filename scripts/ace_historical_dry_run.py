#!/usr/bin/env python3
"""Read-only historical ACE Level-2 importer preview. Never writes archive data."""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import io
import json
import math
import statistics
import urllib.parse
import urllib.request
from collections import Counter

try:
    from scripts.ace_staging_contract import build_staging_preview
except ModuleNotFoundError:  # direct execution: python scripts/ace_historical_dry_run.py
    from ace_staging_contract import build_staging_preview

BASE = "https://cdaweb.gsfc.nasa.gov/hapi"
UTC = dt.timezone.utc
DEFAULT_WINDOW = dt.timedelta(hours=24)
MAX_WINDOW = dt.timedelta(days=7)
SOURCES = {
    "ace-mag-level2": {
        "dataset_id": "AC_H0_MFI", "parameter": "Magnitude",
        "cadence_seconds": 16, "doi": "https://doi.org/10.48322/e0dc-0h53",
    },
    "ace-swepam-level2": {
        "dataset_id": "AC_H0_SWE", "parameter": "Np",
        "cadence_seconds": 64, "doi": "https://doi.org/10.48322/tsfn-6v47",
    },
}


def parse_utc(value: str) -> dt.datetime:
    parsed = dt.datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError(f"timestamp missing timezone: {value!r}")
    return parsed.astimezone(UTC)


def classify_numeric_value(value: str, fill: object = None) -> tuple[str, float | None]:
    """Classify a CSV value without guessing undocumented fill sentinels."""
    token = "" if value is None else str(value).strip()
    if not token:
        return "empty_or_missing", None
    try:
        number = float(token)
    except (TypeError, ValueError):
        return "non_numeric_token", None
    if not math.isfinite(number):
        return "non_finite", None
    if fill is not None:
        try:
            if number == float(fill):
                return "declared_fill_value", None
        except (TypeError, ValueError):
            pass
    return "valid", number


def finite_value(value: str, fill: object = None) -> float | None:
    """Compatibility helper used by tests and callers needing only a number."""
    return classify_numeric_value(value, fill)[1]


def cadence_summary(timestamps: list[dt.datetime], nominal: int) -> dict:
    ordered = sorted(set(timestamps))
    intervals = [(b - a).total_seconds() for a, b in zip(ordered, ordered[1:])]
    return {
        "unique_timestamps": len(ordered),
        "duplicate_timestamp_count": len(timestamps) - len(set(timestamps)),
        "interval_count": len(intervals),
        "median_interval_seconds": statistics.median(intervals) if intervals else None,
        "minimum_interval_seconds": min(intervals) if intervals else None,
        "maximum_interval_seconds": max(intervals) if intervals else None,
        "gap_count_over_1_5x_nominal": sum(x > nominal * 1.5 for x in intervals),
        "nominal_cadence_seconds": nominal,
        "intervals_over_1_5x_nominal": sum(x > nominal * 1.5 for x in intervals),
    }


def rejection_timeline_summary(rejections: list[dict], nominal: int) -> dict:
    """Summarize consecutive rejected samples without interpolating missing values."""
    ordered = sorted(rejections, key=lambda item: item["timestamp_utc"])
    runs = []
    for item in ordered:
        if (not runs or item["category"] != runs[-1]["category"]
                or (item["timestamp_utc"] - runs[-1]["last_timestamp_utc"]).total_seconds() > nominal * 1.5):
            runs.append({
                "category": item["category"], "first_timestamp_utc": item["timestamp_utc"],
                "last_timestamp_utc": item["timestamp_utc"], "rows": 1,
            })
        else:
            runs[-1]["last_timestamp_utc"] = item["timestamp_utc"]
            runs[-1]["rows"] += 1
    for run in runs:
        run["span_seconds"] = (run["last_timestamp_utc"] - run["first_timestamp_utc"]).total_seconds()
        run["first_timestamp_utc"] = run["first_timestamp_utc"].isoformat().replace("+00:00", "Z")
        run["last_timestamp_utc"] = run["last_timestamp_utc"].isoformat().replace("+00:00", "Z")
    return {
        "rejected_timestamp_count": len(ordered),
        "rejection_run_count": len(runs),
        "longest_rejection_run": max(runs, key=lambda x: x["rows"]) if runs else None,
        "rejection_runs_preview": runs[:20],
    }


def data_completeness_summary(rows_seen: int, rows_accepted: int, rows_rejected: dict,
                               requested_end: dt.datetime, latest_accepted: dt.datetime | None,
                               rejection_timeline: dict) -> dict:
    """Quantify sample validity and the accepted-data tail without imputing values."""
    fill_rejected = int(rows_rejected.get("declared_fill_value", 0))
    rejected_total = sum(int(value) for value in rows_rejected.values())
    return {
        "rows_seen": rows_seen,
        "rows_accepted": rows_accepted,
        "rows_rejected_total": rejected_total,
        "accepted_fraction_percent": round(rows_accepted / rows_seen * 100, 2) if rows_seen else None,
        "declared_fill_rows": fill_rejected,
        "declared_fill_fraction_percent": round(fill_rejected / rows_seen * 100, 2) if rows_seen else None,
        "latest_accepted_to_requested_end_seconds": (
            round((requested_end - latest_accepted).total_seconds(), 3) if latest_accepted else None
        ),
        "longest_rejection_run": rejection_timeline.get("longest_rejection_run"),
        "interpretation": "sample validity only; no interpolation or inferred observations",
    }


def duplicate_summary(records: list[dict]) -> dict:
    """Count duplicate timestamps and distinguish identical from conflicting values."""
    grouped = {}
    for record in records:
        grouped.setdefault(record["timestamp_utc"], []).append(record["value"])
    duplicates = [values for values in grouped.values() if len(values) > 1]
    conflicts = [values for values in duplicates if len(set(values)) > 1]
    return {
        "duplicate_timestamp_groups": len(duplicates),
        "conflicting_duplicate_groups": len(conflicts),
        "identical_duplicate_groups": len(duplicates) - len(conflicts),
    }


def get_text(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "X5-ACE-Historical-Dry-Run/1.0"})
    with urllib.request.urlopen(req, timeout=40) as response:
        raw = response.read(16 * 1024 * 1024 + 1)
    if len(raw) > 16 * 1024 * 1024:
        raise ValueError("CDAWeb response exceeds 16 MiB safety limit")
    return raw.decode("utf-8-sig")


def hapi_info(dataset_id: str) -> dict:
    url = BASE + "/info?" + urllib.parse.urlencode({"id": dataset_id})
    info = json.loads(get_text(url))
    if info.get("status", {}).get("code") != 1200:
        raise ValueError(f"{dataset_id}: invalid HAPI status")
    return info


def resolve_window(coverage_start: dt.datetime, coverage_end: dt.datetime,
                   start: dt.datetime | None, end: dt.datetime | None) -> tuple[dt.datetime, dt.datetime]:
    """Return a bounded preview window; never request a multi-year dataset by default."""
    requested_end = min(end or coverage_end, coverage_end)
    requested_start = max(start, coverage_start) if start else max(coverage_start, requested_end - DEFAULT_WINDOW)
    if requested_end <= requested_start:
        raise ValueError("requested interval does not overlap advertised coverage")
    if requested_end - requested_start > MAX_WINDOW:
        raise ValueError("preview interval exceeds 7-day safety limit; split it into smaller windows")
    return requested_start, requested_end


def preview_source(source_id: str, config: dict, start: dt.datetime | None,
                   end: dt.datetime | None, now: dt.datetime) -> dict:
    dataset_id = config["dataset_id"]
    info = hapi_info(dataset_id)
    params = {p.get("name"): p for p in info.get("parameters", []) if isinstance(p, dict)}
    if not params.get("Time") or params["Time"].get("type") != "isotime":
        raise ValueError(f"{dataset_id}: missing timezone-aware HAPI Time parameter")
    parameter = config["parameter"]
    if parameter not in params:
        raise ValueError(f"{dataset_id}: missing parameter {parameter}")
    if not params[parameter].get("units"):
        raise ValueError(f"{dataset_id}: missing units for {parameter}")
    coverage_start, coverage_end = parse_utc(info["startDate"]), parse_utc(info["stopDate"])
    try:
        requested_start, requested_end = resolve_window(coverage_start, coverage_end, start, end)
    except ValueError as exc:
        raise ValueError(f"{dataset_id}: {exc}") from exc

    # Fetch quality/flag fields alongside the measurement. Preserve their raw
    # provider values; their meaning is dataset-specific and is not inferred here.
    quality_params = [name for name in params
                      if name != parameter and ("quality" in name.lower() or "flag" in name.lower())]
    requested_parameters = [parameter, *quality_params]
    query = urllib.parse.urlencode({
        "id": dataset_id,
        "time.min": requested_start.isoformat(timespec="milliseconds").replace("+00:00", "Z"),
        "time.max": requested_end.isoformat(timespec="milliseconds").replace("+00:00", "Z"),
        "format": "csv", "parameters": ",".join(requested_parameters),
    })
    body = get_text(BASE + "/data?" + query).strip()
    if not body:
        rows = []
    else:
        parsed = list(csv.reader(io.StringIO(body)))
        try:
            parse_utc(parsed[0][0])
            rows = parsed
        except (ValueError, IndexError):
            rows = parsed[1:]

    accepted = []
    rejected = Counter()
    rejected_timeline = []
    for row in rows:
        if len(row) < 1 + len(requested_parameters):
            rejected["malformed_row"] += 1
            continue
        try:
            stamp = parse_utc(row[0])
        except ValueError:
            rejected["invalid_timestamp"] += 1
            continue
        if stamp < requested_start or stamp > requested_end:
            rejected["outside_requested_window"] += 1
            continue
        category, value = classify_numeric_value(row[1], params[parameter].get("fill"))
        if category != "valid":
            rejected[category] += 1
            rejected_timeline.append({"timestamp_utc": stamp, "category": category})
            continue
        raw_quality = {}
        for index, name in enumerate(quality_params, start=2):
            raw = row[index].strip()
            metadata = params[name]
            fill = metadata.get("fill")
            is_fill = False
            if fill is not None:
                try:
                    is_fill = float(raw) == float(fill)
                except (TypeError, ValueError):
                    is_fill = raw == str(fill)
            raw_quality[name] = {
                "raw_value": raw,
                "units": metadata.get("units"),
                "fill_value": fill,
                "is_fill_value": is_fill,
                "description": metadata.get("description"),
            }
        accepted.append({"timestamp_utc": stamp, "value": value,
                         "provider_quality_fields": raw_quality})

    stamps = [r["timestamp_utc"] for r in accepted]
    rejection_summary = rejection_timeline_summary(rejected_timeline, config["cadence_seconds"])
    completeness = data_completeness_summary(
        len(rows), len(accepted), dict(rejected), requested_end,
        max(stamps) if stamps else None, rejection_summary,
    )
    age_days = max(0.0, (now - coverage_end).total_seconds() / 86400)
    return {
        "source_id": source_id, "provider": "NASA GSFC SPDF / CDAWeb",
        "dataset_id": dataset_id, "doi": config["doi"], "parameter": parameter,
        "units": params[parameter]["units"], "cadence": cadence_summary(stamps, config["cadence_seconds"]),
        "duplicates": duplicate_summary(accepted),
        "rejection_timeline": rejection_summary,\n        "data_completeness": completeness,
        "requested_start_utc": requested_start.isoformat().replace("+00:00", "Z"),
        "requested_end_utc": requested_end.isoformat().replace("+00:00", "Z"),
        "coverage_start_utc": coverage_start.isoformat().replace("+00:00", "Z"),
        "coverage_end_utc": coverage_end.isoformat().replace("+00:00", "Z"),
        "rows_seen": len(rows), "rows_accepted": len(accepted),
        "rows_rejected": dict(rejected),
        "earliest_accepted_utc": min(stamps).isoformat().replace("+00:00", "Z") if stamps else None,
        "latest_accepted_utc": max(stamps).isoformat().replace("+00:00", "Z") if stamps else None,
        "provider_quality_parameters_discovered": quality_params,
        "provider_quality_status": "raw_values_fetched_not_interpreted" if quality_params else "not_exposed_as_named_parameter",
        "provider_quality_interpretation": "not_interpreted; preserve raw provider values pending dataset documentation",
        "coverage_age_days": round(age_days, 2),
        "historical_only": age_days > 2, "realtime_eligible": age_days <= 2,
        "sample_preview": [{"timestamp_utc": r["timestamp_utc"].isoformat().replace("+00:00", "Z"),
                            "value": r["value"],
                            "provider_quality_fields": r["provider_quality_fields"]} for r in accepted[:5]],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", help="UTC ISO timestamp, inclusive; defaults to 24 hours before the selected end")
    parser.add_argument("--end", help="UTC ISO timestamp, inclusive; defaults to provider coverage end")
    args = parser.parse_args()
    start = parse_utc(args.start) if args.start else None
    end = parse_utc(args.end) if args.end else None
    if start and end and end <= start:
        parser.error("--end must be later than --start")
    if start and end and end - start > MAX_WINDOW:
        parser.error("preview interval cannot exceed 7 days; split it into smaller windows")
    now = dt.datetime.now(UTC)
    results, errors = [], []
    for source_id, config in SOURCES.items():
        try:
            results.append(preview_source(source_id, config, start, end, now))
        except Exception as exc:
            errors.append({"source_id": source_id, "error": f"{type(exc).__name__}: {exc}"})
    report = {
        "checked_at_utc": now.isoformat().replace("+00:00", "Z"),
        "mode": "read-only dry-run; no files written",
        "archive_write_enabled": False,
        "protected_paths": ["data/global-archive/timeseries/", "data/global-archive/latest-status.json"],
        "results": results, "errors": errors,
    }
    # Build a bounded, in-memory staging sample from the first five accepted
    # observations per source. This does not create files or touch archive paths.
    staging = build_staging_preview(report, now.isoformat().replace("+00:00", "Z"))
    report["staging_preview"] = {
        "mode": staging["mode"],
        "archive_write_enabled": staging["archive_write_enabled"],
        "target": staging["target"],
        "record_count": staging["record_count"],
        "records": staging["records"],
        "duplicate_group_count": staging["duplicate_group_count"],
        "conflict_group_count": staging["conflict_group_count"],
        "errors": staging["errors"],
        "quality_limitation": staging["quality_limitation"],
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 1 if errors or staging["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
