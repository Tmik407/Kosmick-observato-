#!/usr/bin/env python3
# Shared X-5 archive collector; scheduled independently of client devices.
"""Build a resilient shared GOES-18/19 Hp-change event archive from NOAA feeds."""
import json
import time
import urllib.request
from bisect import bisect_left
from datetime import datetime, timezone, timedelta
from pathlib import Path

FEEDS = {
    "goes19": ("https://services.swpc.noaa.gov/json/goes/primary/magnetometers-7-day.json", "19"),
    "goes18": ("https://services.swpc.noaa.gov/json/goes/secondary/magnetometers-7-day.json", "18"),
}
ARCHIVE = Path("data/space-weather/goes-hp-events.json")
THRESHOLD_NT = 5.0
TARGET_MINUTES = 15
TOLERANCE_MS = 3 * 60 * 1000
PAIR_WINDOW_MS = 5 * 60 * 1000
RETENTION_DAYS = 365
FETCH_ATTEMPTS = 3
FETCH_RETRY_SECONDS = 5
STALE_AFTER_MINUTES = 45


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def fetch(url):
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "X5-Space-Weather-Archive/1.1",
            "Accept": "application/json",
        },
    )
    last_error = None
    for attempt in range(1, FETCH_ATTEMPTS + 1):
        try:
            with urllib.request.urlopen(req, timeout=30) as response:
                return json.load(response)
        except Exception as exc:
            last_error = exc
            if attempt < FETCH_ATTEMPTS:
                time.sleep(FETCH_RETRY_SECONDS * attempt)
    raise RuntimeError(f"NOAA fetch failed after {FETCH_ATTEMPTS} attempts: {last_error}") from last_error


def parse_time(row):
    raw = row.get("time_tag") or row.get("time") or row.get("timestamp") or row.get("date_time")
    if not raw:
        return None
    raw = str(raw).strip()
    if len(raw) == 16 and raw[10] == " ":
        raw = raw.replace(" ", "T") + ":00Z"
    elif len(raw) == 19 and raw[10] == " ":
        raw = raw.replace(" ", "T") + "Z"
    if raw.endswith(" UTC"):
        raw = raw[:-4] + "+00:00"
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return int(dt.timestamp() * 1000)
    except ValueError:
        return None


def records(data):
    if not isinstance(data, list):
        return []
    if data and isinstance(data[0], list):
        keys = data[0]
        return [dict(zip(keys, row)) for row in data[1:] if isinstance(row, list)]
    return [row for row in data if isinstance(row, dict)]


def events_for(rows, satellite):
    points = []
    for row in records(rows):
        if str(row.get("satellite", "")) != satellite:
            continue
        t = parse_time(row)
        try:
            hp = float(row.get("Hp"))
        except (TypeError, ValueError):
            continue
        if t is not None and hp == hp and abs(hp) < 1e6:
            points.append((t, hp))
    points.sort()
    result = []
    point_times = [point[0] for point in points]
    for index, (t, hp) in enumerate(points):
        target = t - TARGET_MINUTES * 60000
        insert_at = bisect_left(point_times, target, 0, index)
        candidates = []
        for candidate_index in (insert_at - 1, insert_at):
            if 0 <= candidate_index < index:
                old_t, old_hp = points[candidate_index]
                candidates.append((abs(target - old_t), old_t, old_hp))
        if not candidates:
            continue
        distance, old_t, old_hp = min(candidates, key=lambda item: item[0])
        if distance > TOLERANCE_MS:
            continue
        delta = hp - old_hp
        if abs(delta) < THRESHOLD_NT:
            continue
        result.append({
            "time": t,
            "goes" + satellite: round(delta, 2),
            "from": old_t,
            "to": t,
        })
    compact = []
    for event in result:
        key = "goes" + satellite
        if compact and event["time"] - compact[-1]["time"] < 60_000:
            if abs(event[key]) > abs(compact[-1][key]):
                compact[-1] = event
        else:
            compact.append(event)
    return compact


def merge_events(items):
    items.sort(key=lambda event: event["time"])
    merged = []
    for event in items:
        same_key = next((key for key in ("goes18", "goes19") if key in event), None)
        same = next((old for old in reversed(merged)
                     if abs(event["time"] - old["time"]) < 60_000
                     and same_key in old), None)
        if same:
            if abs(float(event[same_key])) > abs(float(same[same_key])):
                same[same_key] = event[same_key]
            same["time"] = max(same["time"], event["time"])
            continue
        match = next((old for old in reversed(merged)
                      if abs(event["time"] - old["time"]) <= PAIR_WINDOW_MS
                      and any(k in event and k not in old for k in ("goes18", "goes19"))), None)
        if match:
            for key in ("goes18", "goes19"):
                if key in event:
                    match[key] = event[key]
            match["time"] = max(match["time"], event["time"])
            match["paired"] = "goes18" in match and "goes19" in match
        else:
            merged.append(dict(event))
    return merged


def load_prior():
    if not ARCHIVE.exists():
        return {}
    try:
        data = json.loads(ARCHIVE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (json.JSONDecodeError, OSError):
        raise RuntimeError(f"Existing archive is unreadable; refusing to replace it: {ARCHIVE}")


def main():
    ARCHIVE.parent.mkdir(parents=True, exist_ok=True)
    prior_data = load_prior()
    prior = prior_data.get("events", [])
    if not isinstance(prior, list):
        raise RuntimeError("Existing archive has an invalid events field; refusing to replace it")

    detected = []
    source_times = dict(prior_data.get("source_latest_utc") or {})
    source_status = dict(prior_data.get("source_status") or {})
    successful_sources = 0

    for key, (url, satellite) in FEEDS.items():
        label = "GOES-" + satellite
        checked_utc = utc_now()
        try:
            data = fetch(url)
            rows = records(data)
            matching = [row for row in rows if str(row.get("satellite", "")) == satellite]
            valid_times = [parse_time(row) for row in matching]
            valid_times = [t for t in valid_times if t is not None]
            if not valid_times:
                raise RuntimeError("NOAA response contained no valid timestamped samples for this satellite")

            latest = datetime.fromtimestamp(max(valid_times) / 1000, timezone.utc).isoformat().replace("+00:00", "Z")
            source_times[label] = latest
            detected.extend(events_for(data, satellite))
            age_minutes = max(0.0, (datetime.now(timezone.utc).timestamp() * 1000 - max(valid_times)) / 60000)
            freshness = "stale" if age_minutes > STALE_AFTER_MINUTES else "ok"
            source_status[label] = {
                "status": freshness,
                "checked_utc": checked_utc,
                "last_successful_sample_utc": latest,
                "age_minutes": round(age_minutes, 1),
                "error": None,
            }
            successful_sources += 1
            print(f"{label}: {freshness.upper()}; latest sample {latest}; age {age_minutes:.1f} min")
        except Exception as exc:
            previous_latest = source_times.get(label)
            source_status[label] = {
                "status": "unavailable",
                "checked_utc": checked_utc,
                "last_successful_sample_utc": previous_latest,
                "error": str(exc)[:500],
            }
            print(f"{label}: UNAVAILABLE; retaining prior samples/events; {exc}")

    if successful_sources == 0:
        raise RuntimeError("Both NOAA feeds failed; existing central archive was left unchanged")

    combined = []
    for event in prior + detected:
        try:
            t = int(event["time"])
        except (KeyError, TypeError, ValueError):
            continue
        if "goes18" not in event and "goes19" not in event:
            continue
        combined.append({**event, "time": t})
    merged = merge_events(combined)
    cutoff = int((datetime.now(timezone.utc) - timedelta(days=RETENTION_DAYS)).timestamp() * 1000)
    merged = [event for event in merged if event["time"] >= cutoff]
    merged.sort(key=lambda event: event["time"])

    output = {
        "schemaVersion": 1,
        "generated_utc": utc_now(),
        "source": "NOAA SWPC GOES 7-day magnetometer feeds",
        "collection_status": (
            "complete"
            if successful_sources == len(FEEDS)
            and all(source_status.get("GOES-" + satellite, {}).get("status") == "ok"
                    for _, satellite in FEEDS.values())
            else "partial"
        ),
        "threshold": {
            "deltaHp_nT": THRESHOLD_NT,
            "window_minutes": TARGET_MINUTES,
            "tolerance_minutes": 3,
        },
        "source_latest_utc": source_times,
        "source_status": source_status,
        "event_count": len(merged),
        "events": merged,
    }
    ARCHIVE.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        f"Saved {len(merged)} events to {ARCHIVE}; "
        f"collection={output['collection_status']}; latest source times={source_times}"
    )


if __name__ == "__main__":
    main()
