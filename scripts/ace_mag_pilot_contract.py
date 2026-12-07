#!/usr/bin/env python3
"""Pure, in-memory contract checks for the bounded ACE MAG pilot.

No network, filesystem, database, or archive writes are performed here.
"""
from __future__ import annotations

import hashlib
import datetime as dt
import math

UTC = dt.timezone.utc
SOURCE_ID = "ace-mag-level2"
DATASET_ID = "AC_H0_MFI"
PARAMETER = "Magnitude"
UNITS = "nT"
DOI = "https://doi.org/10.48322/e0dc-0h53"
CADENCE_SECONDS = 16
PILOT_START = "2026-09-26T23:59:48Z"
PILOT_END = "2026-09-27T23:59:48Z"
CONTRACT_VERSION = "1.0"


def normalize_utc(value: str) -> str:
    """Normalize an offset-aware timestamp to canonical ISO-8601 UTC."""
    try:
        parsed = dt.datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except (AttributeError, TypeError, ValueError) as exc:
        raise ValueError("invalid ISO-8601 timestamp") from exc
    if parsed.tzinfo is None:
        raise ValueError("timestamp must include timezone")
    return parsed.astimezone(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")


def observation_key(record: dict) -> str:
    """Stable identity excludes value so changed values become conflicts."""
    parts = (
        record["source_id"], record["dataset_id"],
        record["parameter"], normalize_utc(record["timestamp_utc"]),
    )
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()


def validate_pilot_record(record: dict) -> dict:
    """Validate one proposed record and return a normalized copy."""
    expected = {
        "source_id": SOURCE_ID,
        "dataset_id": DATASET_ID,
        "parameter": PARAMETER,
        "units": UNITS,
        "dataset_doi": DOI,
        "nominal_cadence_seconds": CADENCE_SECONDS,
        "ingest_contract_version": CONTRACT_VERSION,
    }
    for field, value in expected.items():
        if record.get(field) != value:
            raise ValueError(f"unexpected or missing {field}")
    timestamp = normalize_utc(record.get("timestamp_utc", ""))
    if not (normalize_utc(PILOT_START) <= timestamp <= normalize_utc(PILOT_END)):
        raise ValueError("timestamp outside approved pilot window")
    value = record.get("value")
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError("value must be a finite numeric value")
    required_nonempty = (
        "provider", "retrieved_at_utc", "query_start_utc", "query_end_utc",
        "provider_metadata_fingerprint", "parser_version",
    )
    for field in required_nonempty:
        if not isinstance(record.get(field), str) or not record[field].strip():
            raise ValueError(f"missing {field}")
    for field in ("retrieved_at_utc", "query_start_utc", "query_end_utc"):
        normalize_utc(record[field])
    if normalize_utc(record["query_start_utc"]) != normalize_utc(PILOT_START):
        raise ValueError("query_start_utc does not match approved pilot start")
    if normalize_utc(record["query_end_utc"]) != normalize_utc(PILOT_END):
        raise ValueError("query_end_utc does not match approved pilot end")
    fingerprint = record["provider_metadata_fingerprint"]
    if len(fingerprint) != 64 or any(c not in "0123456789abcdef" for c in fingerprint.lower()):
        raise ValueError("provider_metadata_fingerprint must be a SHA-256 hex digest")
    quality = record.get("quality")
    if not isinstance(quality, dict) or not quality.get("status"):
        raise ValueError("quality status must be explicit; unknown is not a pass")
    normalized = dict(record)
    normalized["timestamp_utc"] = timestamp
    normalized["observation_key"] = observation_key(normalized)
    return normalized


def inspect_batch(records: list[dict]) -> dict:
    """Validate and classify duplicates/conflicts without choosing a winner."""
    accepted = []
    errors = []
    for index, record in enumerate(records):
        try:
            accepted.append((index, validate_pilot_record(record)))
        except (KeyError, TypeError, ValueError) as exc:
            errors.append({"index": index, "error": str(exc)})
    grouped = {}
    for index, record in accepted:
        grouped.setdefault(record["observation_key"], []).append((index, record))
    duplicates = []
    for key, group in grouped.items():
        if len(group) < 2:
            continue
        signatures = {
            (item["value"], item["units"], item["provider_metadata_fingerprint"])
            for _, item in group
        }
        duplicates.append({
            "observation_key": key,
            "indices": [index for index, _ in group],
            "kind": "conflict" if len(signatures) > 1 else "identical_replay",
            "count": len(group),
        })
    return {
        "mode": "in-memory validation only",
        "archive_write_enabled": False,
        "validated_records": [record for _, record in accepted],
        "validated_count": len(accepted),
        "errors": errors,
        "duplicate_groups": duplicates,
        "conflict_group_count": sum(item["kind"] == "conflict" for item in duplicates),
        "identical_replay_group_count": sum(item["kind"] == "identical_replay" for item in duplicates),
    }
