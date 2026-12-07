#!/usr/bin/env python3
"""Audit historical X-5 archive coverage, logical-series cadence gaps, and exact duplicates."""
from __future__ import annotations
import argparse, datetime as dt, json
from collections import defaultdict
from pathlib import Path

DEFAULT_CADENCE = {
    "noaa-wind": 60,
    "noaa-mag": 60,
    "noaa-kp": 10800,
    "gfz-kp": 10800,
    "kyoto-dst": 3600,
}
ROOT = Path("data/global-archive")

def parse_stamp(value):
    if not isinstance(value, str):
        return None
    try:
        parsed = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            return None
        return parsed.astimezone(dt.timezone.utc)
    except ValueError:
        return None

def audit_archive(root: Path) -> dict:
    index_path = root / "timeseries" / "index.json"
    index = json.loads(index_path.read_text(encoding="utf-8"))
    groups = defaultdict(list)
    exact_keys = set()
    exact_duplicates = defaultdict(int)
    invalid = []
    for day in index.get("days", []):
        files = day.get("files") or [day.get("file")]
        for filename in files:
            if not filename:
                continue
            rows = json.loads((root / "timeseries" / filename).read_text(encoding="utf-8"))
            for position, row in enumerate(rows, start=1):
                source = row.get("source")
                stamp = parse_stamp(row.get("time_utc"))
                values = row.get("values")
                if not source or stamp is None or not isinstance(values, dict) or not values:
                    invalid.append({"file": filename, "row": position})
                    continue
                canonical = json.dumps(values, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
                # NOAA publishes several spacecraft under one provider source;
                # GOES publishes parallel energy channels at the same timestamp.
                if source in ("noaa-mag", "noaa-wind") and values.get("source"):
                    series = f"{source}/{values['source']}"
                elif source == "goes-xray" and values.get("energy") is not None:
                    series = f"{source}/{values.get('satellite', 'unknown')}/{values['energy']}"
                else:
                    series = source
                key = (series, stamp.isoformat(), canonical)
                if key in exact_keys:
                    exact_duplicates[series] += 1
                else:
                    exact_keys.add(key)
                groups[series].append(stamp)

    sources = {}
    for source, stamps in sorted(groups.items()):
        unique = sorted(set(stamps))
        cadence = DEFAULT_CADENCE.get(source.split('/', 1)[0])
        gap_count = missing = max_gap = 0
        if cadence and len(unique) > 1:
            for left, right in zip(unique, unique[1:]):
                seconds = round((right - left).total_seconds())
                max_gap = max(max_gap, seconds)
                if seconds > cadence * 1.5:
                    gap_count += 1
                    missing += max(0, round(seconds / cadence) - 1)
        expected = (round((unique[-1] - unique[0]).total_seconds() / cadence) + 1) if cadence and len(unique) > 1 else None
        percent = round(100 * max(0, 1 - missing / max(1, expected)), 2) if expected else None
        sources[source] = {
            "samples": len(stamps),
            "unique_timestamps": len(unique),
            "exact_duplicate_samples": exact_duplicates[source],
            "cadence_seconds": cadence,
            "gap_count": gap_count if cadence else None,
            "missing_samples_estimate": missing if cadence else None,
            "completeness_percent_estimate": percent,
            "max_gap_seconds": max_gap or None,
            "first_time_utc": unique[0].isoformat().replace("+00:00", "Z"),
            "last_time_utc": unique[-1].isoformat().replace("+00:00", "Z"),
            "assessment": "assessed" if cadence else "cadence_unknown",
        }

    warnings = []
    if invalid:
        warnings.append("invalid_samples_present")
    for source, metrics in sources.items():
        if metrics["exact_duplicate_samples"]:
            warnings.append(f"exact_duplicates:{source}")
        if metrics["missing_samples_estimate"]:
            warnings.append(f"cadence_gaps:{source}")
    return {
        "schema_version": "1.0",
        "project": "X-5 GLOBAL SPACE DATA ARCHIVE",
        "generated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat().replace("+00:00", "Z"),
        "archive": {
            "total_days": index.get("total_days"),
            "total_samples": index.get("total_samples"),
            "sources_assessed": len(sources),
            "invalid_samples": len(invalid),
        },
        "methodology": {
            "duplicate_definition": "Exact match of logical series, UTC timestamp, and complete values object; NOAA spacecraft and GOES energy channels are separated.",
            "gap_definition": "Gap greater than 1.5 times configured nominal cadence; missing count estimated between observed endpoints.",
            "limitations": "NOAA MAG/WIND are grouped by values.source spacecraft; GOES X-ray is grouped by satellite and energy channel. No missing samples are inferred before the first or after the last observation. Cadence is not assumed for product-dependent or metadata sources.",
            "cadence_seconds": DEFAULT_CADENCE,
        },
        "sources": sources,
        "warnings": sorted(set(warnings)),
        "state": "warning" if warnings else "ok",
    }

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--output", type=Path, default=ROOT / "quality" / "quality-report.json")
    args = parser.parse_args()
    report = audit_archive(args.root)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    temporary = args.output.with_name(args.output.name + ".tmp")
    temporary.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(args.output)
    print(f"Archive quality {report['state']}: {report['archive']['total_samples']} samples, {len(report['sources'])} sources, {len(report['warnings'])} warnings.")
    for warning in report["warnings"]:
        print(f"WARNING: {warning}")

if __name__ == "__main__":
    main()
