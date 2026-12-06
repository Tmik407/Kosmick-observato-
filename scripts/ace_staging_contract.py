#!/usr/bin/env python3
"""Build a normalized, in-memory ACE staging preview from a read-only dry-run report.

This module never writes archive files. It validates provenance and keeps duplicate
observations visible rather than silently overwriting them.
"""
from __future__ import annotations

import datetime as dt
import math
from collections import defaultdict

UTC = dt.timezone.utc
EXPECTED = {
    "ace-mag-level2": {
        "dataset_id": "AC_H0_MFI",
        "parameter": "Magnitude",
        "cadence_seconds": 16,
        "doi": "https://doi.org/10.48322/e0dc-0h53",
    },
    "ace-swepam-level2": {
        "dataset_id": "AC_H0_SWE",
        "parameter": "Np",
        "cadence_seconds": 64,
        "doi": "https://doi.org/10.48322/tsfn-6v47",
    },
}


def _utc(value: str) -> str:
    parsed = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("timestamp must include timezone")
    return parsed.astimezone(UTC).isoformat().replace("+00:00", "Z")


def build_staging_preview(report: dict, ingested_at_utc: str) -> dict:
    """Normalize preview samples in memory; no filesystem or network access."""
    ingested_at = _utc(ingested_at_utc)
    if report.get("archive_write_enabled") is not False:
        raise ValueError("source report must explicitly disable archive writes")
    if report.get("mode") != "read-only dry-run; no files written":
        raise ValueError("source report is not a recognized read-only dry-run")
    records = []
    errors = []
    for source in report.get("results", []):
        source_id = source.get("source_id")
        expected = EXPECTED.get(source_id)
        if expected is None:
            errors.append({"source_id": source_id, "error": "unregistered ACE source"})
            continue
        for key in ("dataset_id", "parameter", "doi"):
            if source.get(key) != expected[key]:
                errors.append({"source_id": source_id, "error": f"unexpected {key}"})
        if errors and errors[-1].get("source_id") == source_id:
            continue
        units = source.get("units")
        if not isinstance(units, str) or not units.strip():
            errors.append({"source_id": source_id, "error": "missing parameter units"})
            continue
        quality_parameters = source.get("provider_quality_parameters_discovered", [])
        quality_status = source.get("provider_quality_status", "unknown")
        for sample in source.get("sample_preview", []):
            try:
                timestamp = _utc(sample["timestamp_utc"])
                value = float(sample["value"])
                if not math.isfinite(value):
                    raise ValueError("non-finite value")
            except (KeyError, TypeError, ValueError) as exc:
                errors.append({"source_id": source_id, "error": f"invalid sample: {exc}"})
                continue
            records.append({
                "source_id": source_id,
                "provider": "NASA GSFC SPDF / CDAWeb",
                "dataset_id": expected["dataset_id"],
                "doi": expected["doi"],
                "timestamp_utc": timestamp,
                "parameter": expected["parameter"],
                "value": value,
                "units": units,
                "cadence_seconds": expected["cadence_seconds"],
                "quality": {
                    "provider_fields": sample.get("provider_quality_fields", {}),
                    "provider_quality_parameters_discovered": quality_parameters,
                    "provider_quality_status": quality_status,
                    "local_validation": "finite_numeric_value_and_timezone_valid",
                    "interpretation": "raw provider values preserved; no pass/fail meaning inferred",
                    "note": "Provider quality fields are preserved verbatim and not interpreted by this preview.",
                },
                "ingested_at_utc": ingested_at,
            })

    by_key = defaultdict(list)
    for record in records:
        key = (record["source_id"], record["dataset_id"],
               record["parameter"], record["timestamp_utc"])
        by_key[key].append(record["value"])
    duplicates = []
    for key, values in by_key.items():
        if len(values) > 1:
            duplicates.append({
                "source_id": key[0], "dataset_id": key[1],
                "parameter": key[2], "timestamp_utc": key[3],
                "count": len(values),
                "conflicting_values": sorted(set(values)) if len(set(values)) > 1 else [],
            })
    return {
        "mode": "in-memory ACE staging preview; no files written",
        "archive_write_enabled": False,
        "target": "staging-only; no production archive destination",
        "records": records,
        "record_count": len(records),
        "duplicate_groups": duplicates,
        "duplicate_group_count": len(duplicates),
        "conflict_group_count": sum(bool(x["conflicting_values"]) for x in duplicates),
        "errors": errors,
        "quality_limitation": "Raw provider quality fields are preserved when supplied; semantic interpretation is pending dataset documentation. No flags are synthesized.",
    }
