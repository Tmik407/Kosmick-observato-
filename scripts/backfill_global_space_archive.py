#!/usr/bin/env python3
"""Safely backfill missing UTC days from official GFZ and NOAA NCEI archives.

Default mode is dry-run. Use --apply only after reviewing the printed plan.
Existing rows are never removed or replaced; exact source/time/values matches
are skipped. The script updates daily files and the timeseries index only.
"""
from __future__ import annotations
import argparse
import datetime as dt
import json
import urllib.parse
import urllib.request
from collections import defaultdict
from pathlib import Path

ROOT = Path("data/global-archive")
GFZ_URL = "https://kp.gfz.de/app/json/"
NOAA_BASE = "https://www.ngdc.noaa.gov/stp/space-weather/swpc-products/temp/usaf"
UTC = dt.timezone.utc


def parse_utc(value):
    try:
        parsed = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            return None
        return parsed.astimezone(UTC)
    except (TypeError, ValueError):
        return None


def fetch_json(url):
    request = urllib.request.Request(url, headers={
        "User-Agent": "X5-Global-Space-Archive/1.0",
        "Accept": "application/json",
    })
    with urllib.request.urlopen(request, timeout=30) as response:
        if response.status != 200:
            raise RuntimeError(f"HTTP {response.status}: {url}")
        raw = response.read(32 * 1024 * 1024 + 1)
    if len(raw) > 32 * 1024 * 1024:
        raise ValueError(f"Provider response exceeds 32 MiB: {url}")
    payload = json.loads(raw.decode("utf-8-sig"))
    if not isinstance(payload, (dict, list)):
        raise ValueError(f"Unexpected JSON root: {url}")
    return payload


def sample_key(row):
    return (row.get("source"), row.get("time_utc"),
            json.dumps(row.get("values", {}), sort_keys=True, ensure_ascii=False))


def normalize_noaa(payload, source):
    """Normalize NOAA NCEI daily RTSW data in either object or header-table form."""
    if not isinstance(payload, list) or not payload:
        raise ValueError(f"Unexpected NOAA daily table for {source}")

    def normalize_record(record, time_key):
        raw_stamp = str(record.get(time_key, ""))
        try:
            stamp = dt.datetime.fromisoformat(raw_stamp.replace("Z", "+00:00"))
            if stamp.tzinfo is None:
                # NOAA NCEI daily RTSW files publish UTC timestamps without an offset.
                stamp = stamp.replace(tzinfo=UTC)
            stamp = stamp.astimezone(UTC)
        except ValueError:
            return None
        values = {str(key): value for key, value in record.items()
                  if str(key).lower() not in ("time_tag", "datetime", "time", "timestamp")
                  and isinstance(value, (str, int, float, bool))}
        if not values:
            return None
        return {"source": source, "time_utc": stamp.isoformat().replace("+00:00", "Z"),
                "values": values}

    # The NOAA NCEI historical daily files are arrays of JSON objects.
    if all(isinstance(item, dict) for item in payload):
        output = []
        for record in payload:
            lower = {str(key).lower(): key for key in record}
            time_key = next((lower[key] for key in
                             ("time_tag", "datetime", "time", "timestamp") if key in lower), None)
            if time_key is None:
                continue
            row = normalize_record(record, time_key)
            if row:
                output.append(row)
        if not output:
            raise ValueError(f"NOAA object array has no recognized timestamp/value records: {source}")
        return output

    # Also support SWPC-style positional tables with a header row.
    if not isinstance(payload[0], list) or len(payload) < 2:
        raise ValueError(f"Unexpected NOAA daily table for {source}")
    headers = [str(x) for x in payload[0]]
    lower = [x.lower() for x in headers]
    time_i = next((i for i, key in enumerate(lower)
                   if key in ("time_tag", "datetime", "time", "timestamp")), None)
    if time_i is None:
        raise ValueError(f"NOAA table has no timestamp column: {source}")
    output = []
    for row in payload[1:]:
        if not isinstance(row, list) or time_i >= len(row):
            continue
        record = {headers[i]: row[i] for i in range(min(len(headers), len(row)))}
        time_key = headers[time_i]
        normalized = normalize_record(record, time_key)
        if normalized:
            output.append(normalized)
    if not output:
        raise ValueError(f"NOAA table has no recognized timestamp/value records: {source}")
    return output


def normalize_gfz(payload):
    if not isinstance(payload, dict):
        raise ValueError("GFZ response must be a JSON object")
    status = payload.get("status")
    if isinstance(status, dict) and status.get("code") not in (None, 1200):
        raise ValueError(f"GFZ API status error: {status}")
    stamps = payload.get("datetime")
    values = payload.get("Kp")
    statuses = payload.get("status")
    if not isinstance(stamps, list) or not isinstance(values, list):
        raise ValueError("GFZ response is missing datetime[] or Kp[]")
    output = []
    for i, (raw_stamp, value) in enumerate(zip(stamps, values)):
        stamp = parse_utc(raw_stamp)
        if stamp is None or value in (None, ""):
            continue
        time_text = stamp.isoformat().replace("+00:00", "Z")
        # Match the existing collector's representation: one record per
        # parallel GFZ field, rather than combining fields into a new shape.
        output.append({"source": "gfz-kp", "time_utc": time_text,
                       "values": {"Kp": value}})
        if isinstance(statuses, list) and i < len(statuses) and statuses[i] not in (None, ""):
            output.append({"source": "gfz-kp", "time_utc": time_text,
                           "values": {"status": statuses[i]}})
    return output


def read_archive(root):
    index_path = root / "timeseries" / "index.json"
    index = json.loads(index_path.read_text(encoding="utf-8"))
    by_source = defaultdict(list)
    for day in index.get("days", []):
        filenames = day.get("files") or [day.get("file")]
        for filename in filenames:
            if not filename:
                continue
            rows = json.loads((root / "timeseries" / filename).read_text(encoding="utf-8"))
            for row in rows:
                if row.get("source") and parse_utc(row.get("time_utc")):
                    by_source[row["source"]].append(row)
    return index, by_source


def missing_days(rows):
    stamps = [parse_utc(row["time_utc"]) for row in rows]
    stamps = [stamp for stamp in stamps if stamp]
    if not stamps:
        return []
    first, last = min(stamps).date(), max(stamps).date()
    existing = {stamp.date() for stamp in stamps}
    result = []
    day = first
    while day <= last:
        if day not in existing:
            result.append(day.isoformat())
        day += dt.timedelta(days=1)
    return result


def make_plan(root=ROOT, fetcher=fetch_json):
    _, by_source = read_archive(root)
    plan = {}
    for source in ("gfz-kp", "noaa-mag", "noaa-wind"):
        rows = by_source.get(source, [])
        days = missing_days(rows)
        if not days:
            plan[source] = {"missing_days": [], "candidate_samples": 0}
            continue
        candidates = []
        if source == "gfz-kp":
            start = min(days) + "T00:00:00Z"
            end = (dt.date.fromisoformat(max(days)) + dt.timedelta(days=1)).isoformat() + "T00:00:00Z"
            query = urllib.parse.urlencode({"start": start, "end": end, "index": "Kp"})
            candidates = normalize_gfz(fetcher(GFZ_URL + "?" + query))
            candidates = [row for row in candidates if row["time_utc"][:10] in days]
        else:
            folder, prefix = (("mag", "rtsw-mag-1m") if source == "noaa-mag"
                              else ("plasma", "rtsw-wind-1m"))
            for day in days:
                url = f"{NOAA_BASE}/{folder}/{prefix}_{day.replace('-', '')}.json"
                candidates.extend(normalize_noaa(fetcher(url), source))
        plan[source] = {"missing_days": days, "candidate_samples": len(candidates),
                        "samples": candidates}
    return plan


def apply_plan(root, plan):
    archive = root / "timeseries"
    archive.mkdir(parents=True, exist_ok=True)
    added = 0
    by_day = defaultdict(list)
    for source_data in plan.values():
        for row in source_data.get("samples", []):
            by_day[row["time_utc"][:10]].append(row)
    for day, incoming in sorted(by_day.items()):
        paths = sorted(archive.glob(f"{day}*.json"),
                       key=lambda p: (0 if p.name == f"{day}.json" else 1, p.name))
        known = set()
        for path in paths:
            rows = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(rows, list):
                raise ValueError(f"Invalid archive chunk: {path}")
            known.update(sample_key(row) for row in rows if isinstance(row, dict))
        new_rows = []
        for row in incoming:
            key = sample_key(row)
            if key not in known:
                known.add(key)
                new_rows.append(row)
        if new_rows:
            target = paths[-1] if paths else archive / f"{day}.json"
            existing = json.loads(target.read_text(encoding="utf-8")) if target.exists() else []
            existing.extend(new_rows)
            existing.sort(key=lambda row: (row.get("time_utc", ""), row.get("source", "")))
            temp = target.with_name(target.name + ".tmp")
            temp.write_text(json.dumps(existing, ensure_ascii=False, indent=2) + "\n",
                            encoding="utf-8")
            temp.replace(target)
            added += len(new_rows)
    manifest = rebuild_index(archive)

    # Keep latest-status.json synchronized with the authoritative timeseries index.
    status_path = root / "latest-status.json"
    if status_path.exists():
        status = json.loads(status_path.read_text(encoding="utf-8"))
        archive_status = status.setdefault("timeseries_archive", {})
        archive_status.update({
            "total_days": manifest["total_days"],
            "total_samples": manifest["total_samples"],
            "index_updated_at_utc": manifest["updated_at_utc"],
            "historical_backfill_samples_added": added,
        })
        temp_status = status_path.with_name(status_path.name + ".tmp")
        temp_status.write_text(json.dumps(status, ensure_ascii=False, indent=2) + "\\n",
                               encoding="utf-8")
        temp_status.replace(status_path)
    return added


def rebuild_index(archive):
    grouped = defaultdict(list)
    for path in archive.glob("????-??-??*.json"):
        if path.name != "index.json":
            grouped[path.name[:10]].append(path)
    days = []
    for day, paths in sorted(grouped.items()):
        paths.sort(key=lambda p: (0 if p.name == f"{day}.json" else 1, p.name))
        counts, total = {}, 0
        for path in paths:
            rows = json.loads(path.read_text(encoding="utf-8"))
            total += len(rows)
            for row in rows:
                source = row.get("source", "unknown")
                counts[source] = counts.get(source, 0) + 1
        entry = {"date": day, "samples": total, "sources": counts}
        if len(paths) == 1:
            entry["file"] = paths[0].name
        else:
            entry["files"] = [p.name for p in paths]
        days.append(entry)
    manifest = {"schema_version": "1.0", "project": "X-5 GLOBAL SPACE DATA ARCHIVE",
                "updated_at_utc": dt.datetime.now(UTC).isoformat(),
                "days": days, "total_days": len(days),
                "total_samples": sum(item["samples"] for item in days)}
    temp = archive / "index.json.tmp"
    temp.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8")
    temp.replace(archive / "index.json")
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--apply", action="store_true",
                        help="Append validated missing-day samples; default is dry-run.")
    args = parser.parse_args()
    plan = make_plan(args.root)
    summary = {source: {"missing_days": item["missing_days"],
                        "candidate_samples": item["candidate_samples"]}
               for source, item in plan.items()}
    print(json.dumps({"mode": "apply" if args.apply else "dry-run",
                      "plan": summary}, ensure_ascii=False, indent=2))
    if args.apply:
        added = apply_plan(args.root, plan)
        print(f"Added {added} new samples; existing rows were preserved.")
        from archive_quality_audit import audit_archive
        report = audit_archive(args.root)
        output = args.root / "quality" / "quality-report.json"
        output.parent.mkdir(parents=True, exist_ok=True)
        temp = output.with_name(output.name + ".tmp")
        temp.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                        encoding="utf-8")
        temp.replace(output)
        print(f"Post-backfill audit: {report['state']} ({len(report['warnings'])} warnings).")


if __name__ == "__main__":
    main()
