#!/usr/bin/env python3
"""Build compact five-minute archive views for mobile seven-day browsing."""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
from collections import defaultdict
from pathlib import Path
from typing import Any


def bucket_time(value: str, minutes: int = 5) -> str:
    stamp = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    stamp = stamp.astimezone(dt.timezone.utc)
    minute = (stamp.minute // minutes) * minutes
    stamp = stamp.replace(minute=minute, second=0, microsecond=0)
    return stamp.isoformat(timespec="seconds").replace("+00:00", "Z")


def aggregate_records(records: list[dict[str, Any]], bucket_minutes: int = 5) -> list[dict[str, Any]]:
    """Average numeric values within five-minute source/series buckets."""
    series_identity = {"satellite", "satellite_id", "energy", "energy_range", "channel",
                       "parameter", "instrument", "provider", "station", "dataset"}
    preserve_last = {"station_count", "sample_size", "version_code"}
    groups: dict[tuple[Any, ...], dict[str, Any]] = {}
    for row in records:
        source = row.get("source")
        stamp = row.get("time_utc")
        values = row.get("values")
        if not source or not isinstance(stamp, str) or not isinstance(values, dict):
            continue
        try:
            bucket = bucket_time(stamp, bucket_minutes)
        except (TypeError, ValueError):
            continue

        identity = tuple(sorted(
            (key, value) for key, value in values.items()
            if isinstance(value, (str, bool)) or
            (key in series_identity and isinstance(value, (int, float)))
        ))
        key = (bucket, source, identity)
        group = groups.setdefault(key, {
            "time_utc": bucket,
            "source": source,
            "values": dict(identity),
            "_sums": defaultdict(float),
            "_counts": defaultdict(int),
            "_last": {},
        })
        for name, value in values.items():
            if name in preserve_last or name.endswith("_flag"):
                group["_last"][name] = value
                continue
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                continue
            number = float(value)
            if not math.isfinite(number) or number == 99999:
                continue
            group["_sums"][name] += number
            group["_counts"][name] += 1

    output = []
    for group in groups.values():
        values = dict(group["values"])
        for name, total in group["_sums"].items():
            values[name] = round(total / group["_counts"][name], 6)
        values.update(group["_last"])
        output.append({
            "time_utc": group["time_utc"],
            "source": group["source"],
            "values": values,
            "aggregation": f"mean_{bucket_minutes}min",
        })
    output.sort(key=lambda item: (item["time_utc"], item["source"], json.dumps(item["values"], sort_keys=True, ensure_ascii=False)))
    return output


def build_mobile_views(site_root: Path, bucket_minutes: int = 5) -> dict[str, int]:
    archive = site_root / "data" / "global-archive" / "timeseries"
    index_path = archive / "index.json"
    index = json.loads(index_path.read_text(encoding="utf-8"))
    output_dir = archive / "mobile"
    output_dir.mkdir(parents=True, exist_ok=True)
    stats = {"days": 0, "raw_records": 0, "mobile_records": 0, "bytes": 0}

    for day in index.get("days", []):
        date = day.get("date")
        if not date:
            continue
        filenames = day.get("files") or [day.get("file")]
        records: list[dict[str, Any]] = []
        for filename in filenames:
            if not filename:
                continue
            path = archive / filename
            chunk = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(chunk, list):
                raise ValueError(f"Daily archive is not a JSON list: {path}")
            records.extend(chunk)
        compact = aggregate_records(records, bucket_minutes)
        target = output_dir / f"{date}.json"
        payload = json.dumps(compact, ensure_ascii=False, separators=(",", ":")) + "\n"
        target.write_text(payload, encoding="utf-8")
        stats["days"] += 1
        stats["raw_records"] += len(records)
        stats["mobile_records"] += len(compact)
        stats["bytes"] += len(payload.encode("utf-8"))
        print(f"{date}: {len(records)} → {len(compact)} záznamů ({len(payload.encode('utf-8')):,} B)")

    print(
        "Mobilní archiv: "
        f"{stats['days']} dní, {stats['raw_records']} → {stats['mobile_records']} záznamů, "
        f"{stats['bytes']:,} B."
    )
    return stats


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--site-root", type=Path, default=Path("_site"))
    parser.add_argument("--bucket-minutes", type=int, default=5)
    args = parser.parse_args()
    if args.bucket_minutes < 1 or 60 % args.bucket_minutes:
        raise SystemExit("--bucket-minutes musí být kladný dělitel 60.")
    build_mobile_views(args.site_root, args.bucket_minutes)


if __name__ == "__main__":
    main()
