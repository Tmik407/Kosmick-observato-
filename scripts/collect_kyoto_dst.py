#!/usr/bin/env python3
"""Collect hourly Kyoto WDC Dst index through its official HAPI service."""
from __future__ import annotations

import datetime as dt
import json
import math
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path("data/global-archive")
ARCHIVE = ROOT / "timeseries"
STATUS = ROOT / "geomagnetic" / "dst-status.json"
ENDPOINT = "https://wdc.kugi.kyoto-u.ac.jp/hapi/data"
LOOKBACK_DAYS = 45


def parse_utc(value):
    try:
        stamp = dt.datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
        if stamp.tzinfo is None:
            return None
        return stamp.astimezone(dt.timezone.utc)
    except (TypeError, ValueError):
        return None


def parse_hapi_json(payload):
    """Parse HAPI JSON using parameter metadata and its explicit fill value."""
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
        raise ValueError("Kyoto HAPI JSON response has no data array")
    params = payload.get("parameters", [])
    names = [str(p.get("name", "")).lower() for p in params if isinstance(p, dict)]
    dst_index = next((i for i, name in enumerate(names)
                      if name in ("dstvalue", "dst", "dst_nt")), None)
    time_index = next((i for i, p in enumerate(params)
                       if isinstance(p, dict) and (p.get("type") == "isotime" or str(p.get("name", "")).lower() in ("time", "timestamp"))), 0)
    version_index = next((i for i, name in enumerate(names) if name == "versioncode"), None)
    if dst_index is None:
        raise ValueError("Kyoto HAPI JSON metadata has no Dst parameter")
    fill = params[dst_index].get("fill") if dst_index < len(params) else 99999
    if not payload["data"]:
        raise ValueError("Kyoto HAPI returned an empty Dst data array")
    output = []
    levels = {0: "real_time", 1: "provisional", 2: "final"}
    for record in payload["data"]:
        if not isinstance(record, list) or max(time_index, dst_index) >= len(record):
            continue
        stamp = parse_utc(record[time_index])
        if stamp is None:
            continue
        try:
            value = float(record[dst_index])
            if not math.isfinite(value) or (fill is not None and value == float(fill)) or abs(value) > 5000:
                value = None
        except (TypeError, ValueError):
            value = None
        version = None
        if version_index is not None and version_index < len(record):
            try:
                version = int(record[version_index])
            except (TypeError, ValueError):
                pass
        level = levels.get(version // 10) if version is not None else "unknown"
        output.append({
            "source": "kyoto-dst",
            "time_utc": stamp.isoformat().replace("+00:00", "Z"),
            "values": {"dst_nt": value, "dataset": "hour_dst",
                       "version_code": version, "processing_level": level}
        })
    if not output:
        raise ValueError("Kyoto HAPI returned no parseable hourly Dst records")
    unique = {row["time_utc"]: row for row in output}
    return [unique[key] for key in sorted(unique)]


def persist(rows):
    ARCHIVE.mkdir(parents=True, exist_ok=True)
    by_day = {}
    for row in rows:
        by_day.setdefault(row["time_utc"][:10], []).append(row)
    added = 0
    for day, incoming in by_day.items():
        day_files = sorted(
            (p for p in ARCHIVE.glob(f"{day}*.json") if p.name != "index.json"),
            key=lambda p: (0 if p.name == f"{day}.json" else 1, p.name),
        )
        target = day_files[-1] if day_files else ARCHIVE / f"{day}.json"
        target_rows = []
        known = set()
        for existing_path in day_files:
            try:
                existing = json.loads(existing_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise ValueError(f"Cannot merge existing archive file {existing_path}: {exc}") from exc
            if not isinstance(existing, list):
                raise ValueError(f"Existing daily archive is not a JSON list: {existing_path}")
            if existing_path == target:
                target_rows = existing
            for old in existing:
                if isinstance(old, dict):
                    # Preserve different Kyoto processing-level revisions, but
                    # do not duplicate an identical source/timestamp/value tuple.
                    known.add((
                        old.get("source"), old.get("time_utc"),
                        json.dumps(old.get("values", {}), sort_keys=True),
                    ))
        changed = False
        for row in incoming:
            key = (
                row["source"], row["time_utc"],
                json.dumps(row.get("values", {}), sort_keys=True),
            )
            if key not in known:
                target_rows.append(row)
                known.add(key)
                added += 1
                changed = True
        if changed:
            target_rows.sort(key=lambda r: (r.get("time_utc", ""), r.get("source", "")))
            temporary = target.with_name(target.name + ".tmp")
            temporary.write_text(
                json.dumps(target_rows, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            temporary.replace(target)
    return added

def rebuild_index():
    grouped = {}
    for path in ARCHIVE.glob("????-??-??*.json"):
        if path.name == "index.json":
            continue
        day = path.name[:10]
        if len(day) == 10 and day[4] == "-" and day[7] == "-":
            grouped.setdefault(day, []).append(path)
    days = []
    for day, paths in sorted(grouped.items()):
        paths.sort(key=lambda p: (0 if p.name == f"{day}.json" else 1, p.name))
        counts, total = {}, 0
        filenames = []
        for path in paths:
            filenames.append(path.name)
            chunk = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(chunk, list):
                raise ValueError(f"Invalid archive JSON list: {path}")
            total += len(chunk)
            for row in chunk:
                source = row.get("source", "unknown")
                counts[source] = counts.get(source, 0) + 1
        entry = {"date": day, "samples": total, "sources": counts}
        if len(filenames) == 1:
            entry["file"] = filenames[0]
        else:
            entry["files"] = filenames
        days.append(entry)
    manifest = {"schema_version": "1.0", "project": "X-5 GLOBAL SPACE DATA ARCHIVE",
                "updated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
                "days": days, "total_days": len(days),
                "total_samples": sum(item["samples"] for item in days)}
    index_path = ARCHIVE / "index.json"
    temporary = index_path.with_name(index_path.name + ".tmp")
    temporary.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(index_path)
    return manifest


def main():
    now = dt.datetime.now(dt.timezone.utc)
    start = now - dt.timedelta(days=LOOKBACK_DAYS)
    params = {"dataset": "hour_dst", "start": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
              "stop": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "format": "json"}
    url = ENDPOINT + "?" + urllib.parse.urlencode(params)
    request = urllib.request.Request(url, headers={"User-Agent": "X5-Global-Space-Archive/1.0",
                                                    "Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=30) as response:
        raw = response.read(8 * 1024 * 1024 + 1)
        http_status = response.status
    if len(raw) > 8 * 1024 * 1024:
        raise ValueError("Kyoto Dst response exceeds 8 MiB safety limit")
    payload = json.loads(raw.decode("utf-8-sig", errors="replace"))
    api_status = payload.get("status", {}) if isinstance(payload, dict) else {}
    if isinstance(api_status, dict) and api_status.get("code") not in (None, 1200):
        raise ValueError(f"Kyoto HAPI API status: {api_status}")
    rows = parse_hapi_json(payload)
    added = persist(rows)
    index = rebuild_index()
    values = [r["values"]["dst_nt"] for r in rows if r["values"]["dst_nt"] is not None]
    status = {
        "schema_version": "1.0",
        "source": "World Data Center for Geomagnetism, Kyoto University",
        "dataset_id": "hour_dst",
        "dataset_title": "Dst Index (Best Available, 1-hour)",
        "endpoint": ENDPOINT,
        "doi": "10.17593/14515-74000",
        "checked_at_utc": now.isoformat().replace("+00:00", "Z"),
        "requested_from_utc": start.isoformat().replace("+00:00", "Z"),
        "requested_to_utc": now.isoformat().replace("+00:00", "Z"),
        "http_status": http_status,
        "records_received": len(rows),
        "records_added": added,
        "valid_numeric_records": len(values),
        "latest_data_time_utc": rows[-1]["time_utc"],
        "latest_dst_nt": values[-1] if values else None,
        "minimum_dst_nt_in_window": min(values) if values else None,
        "processing_levels": {"0": "real_time", "1": "provisional", "2": "final"},
        "archive_days": index["total_days"],
        "archive_samples": index["total_samples"],
        "quality_note": "Best Available hourly Dst; each record retains versionCode and processing_level because quicklook/provisional/final revisions can coexist."
    }
    # Kyoto runs after the main collector and adds Dst observations to the
    # shared archive. Synchronize the main status snapshot with the rebuilt
    # index so the public archive never reports stale totals.
    latest_status_path = ROOT / "latest-status.json"
    latest_status = json.loads(latest_status_path.read_text(encoding="utf-8"))
    archive_status = latest_status.setdefault("timeseries_archive", {})
    archive_status["total_days"] = index["total_days"]
    archive_status["total_samples"] = index["total_samples"]
    archive_status["index_updated_at_utc"] = index["updated_at_utc"]
    temporary_latest = latest_status_path.with_name(latest_status_path.name + ".tmp")
    temporary_latest.write_text(
        json.dumps(latest_status, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary_latest.replace(latest_status_path)

    STATUS.parent.mkdir(parents=True, exist_ok=True)
    temporary_status = STATUS.with_name(STATUS.name + ".tmp")
    temporary_status.write_text(json.dumps(status, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary_status.replace(STATUS)
    print(json.dumps(status, ensure_ascii=False))


if __name__ == "__main__":
    main()
