#!/usr/bin/env python3
"""Derive a conservative GOES long-channel flare-event catalogue from archived samples.

This is an X-5 threshold-based detection product, not NOAA's official event list.
Only electron-corrected 0.1–0.8 nm samples are used; no interpolation is performed.
"""
from __future__ import annotations

import json
import math
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("data/global-archive")
TIMESERIES = ROOT / "timeseries"
OUT = ROOT / "flares" / "events.json"
THRESHOLD_W_M2 = 1e-6  # C1.0; lower classes are not event-detected in this catalogue.
MERGE_GAP_SECONDS = 10 * 60


def parse_time(value):
    try:
        stamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if stamp.tzinfo is None:
            return None
        return stamp.astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


def flare_class(flux):
    # Standard GOES peak-flux boundaries: C1=1e-6, M1=1e-5, X1=1e-4 W/m².
    if flux < 1e-6:
        return "B"
    if flux < 1e-5:
        return "C"
    if flux < 1e-4:
        return "M"
    return "X"


def class_label(flux):
    return f"{flare_class(flux)}{flux / {'B': 1e-7, 'C': 1e-6, 'M': 1e-5, 'X': 1e-4}[flare_class(flux)]:.1f}"


def extract_long_channel(rows):
    """Choose the best-covered satellite, then retain one clean long-channel sample per UTC minute."""
    by_satellite = Counter()
    candidates = []
    rejected_contamination = 0
    for row in rows:
        if not isinstance(row, dict) or row.get("source") != "goes-xray":
            continue
        values = row.get("values") or {}
        energy = str(values.get("energy", "")).lower().replace(" ", "")
        if energy not in ("0.1-0.8nm", "0.1-0.8nm"):
            continue
        if values.get("electron_contaminaton") is True or values.get("electron_contamination") is True:
            rejected_contamination += 1
            continue
        stamp = parse_time(row.get("time_utc"))
        flux = values.get("flux")
        satellite = values.get("satellite")
        if stamp is None or isinstance(flux, bool) or not isinstance(flux, (int, float)):
            continue
        flux = float(flux)
        if not math.isfinite(flux) or flux <= 0 or flux > 1:
            continue
        sat = str(satellite) if satellite is not None else "unknown"
        by_satellite[sat] += 1
        candidates.append((stamp, sat, flux))
    if not candidates:
        return [], {"selected_satellite": None, "satellites_seen": {}, "electron_contamination_rejected": rejected_contamination}
    # Prefer the satellite with the broadest clean coverage in the retained archive.
    selected = sorted(by_satellite, key=lambda sat: (-by_satellite[sat], sat))[0]
    by_minute = {}
    for stamp, sat, flux in candidates:
        if sat != selected:
            continue
        minute = stamp.replace(second=0, microsecond=0)
        current = by_minute.get(minute)
        if current is None or flux > current["flux"]:
            by_minute[minute] = {"time": minute, "flux": flux, "satellite": sat}
    samples = [by_minute[t] for t in sorted(by_minute)]
    return samples, {
        "selected_satellite": selected,
        "satellites_seen": dict(by_satellite),
        "electron_contamination_rejected": rejected_contamination,
    }


def detect_events(samples, threshold=THRESHOLD_W_M2, merge_gap=MERGE_GAP_SECONDS):
    """Group C1.0+ long-channel intervals; merge short sub-threshold gaps."""
    active = [sample for sample in samples if sample["flux"] >= threshold]
    if not active:
        return []
    groups = []
    current = [active[0]]
    for sample in active[1:]:
        gap = (sample["time"] - current[-1]["time"]).total_seconds()
        if gap <= merge_gap:
            current.append(sample)
        else:
            groups.append(current)
            current = [sample]
    groups.append(current)

    events = []
    for group in groups:
        peak = max(group, key=lambda item: item["flux"])
        start, end = group[0]["time"], group[-1]["time"]
        flux = peak["flux"]
        events.append({
            "event_id": f"GOES-{start.strftime('%Y%m%dT%H%MZ')}-{peak['satellite']}",
            "start_utc": start.isoformat().replace("+00:00", "Z"),
            "peak_time_utc": peak["time"].isoformat().replace("+00:00", "Z"),
            "end_utc": end.isoformat().replace("+00:00", "Z"),
            "satellite": peak["satellite"],
            "peak_flux_w_m2": flux,
            "peak_class": class_label(flux),
            "class_group": flare_class(flux),
            "duration_minutes": round((end - start).total_seconds() / 60, 1),
            "samples_above_c1": len(group),
            "max_gap_seconds_within_event": max(
                [round((b["time"] - a["time"]).total_seconds()) for a, b in zip(group, group[1:])] or [0]
            ),
            "detection_threshold_w_m2": threshold,
            "method": "GOES 0.1–0.8 nm flux threshold; gaps up to 10 min merged; no interpolation",
        })
    return events


def load_archive_rows():
    index = json.loads((TIMESERIES / "index.json").read_text(encoding="utf-8"))
    rows = []
    for day in index.get("days", []):
        files = day.get("files") or [day.get("file")]
        for filename in files:
            if not filename:
                continue
            chunk = json.loads((TIMESERIES / filename).read_text(encoding="utf-8"))
            rows.extend(chunk)
    return rows, index


def build_catalog(rows, index, generated_at=None):
    samples, selection = extract_long_channel(rows)
    events = detect_events(samples)
    counts = Counter(event["class_group"] for event in events)
    return {
        "schema_version": "1.0",
        "project": "X-5 GLOBAL SPACE DATA ARCHIVE",
        "product": "GOES X-ray flare events derived from archived samples",
        "generated_at_utc": (generated_at or datetime.now(timezone.utc)).isoformat().replace("+00:00", "Z"),
        "source": "NOAA GOES X-ray flux, 0.1–0.8 nm long channel",
        "source_endpoint": "https://services.swpc.noaa.gov/json/goes/primary/xrays-1-day.json",
        "archive_coverage": {
            "first_sample_utc": samples[0]["time"].isoformat().replace("+00:00", "Z") if samples else None,
            "last_sample_utc": samples[-1]["time"].isoformat().replace("+00:00", "Z") if samples else None,
            "archived_days": index.get("total_days", 0),
            "total_archive_samples": index.get("total_samples", 0),
            "clean_long_channel_samples": len(samples),
        },
        "methodology": {
            "threshold_w_m2": THRESHOLD_W_M2,
            "threshold_class": "C1.0",
            "classification": "A 1e-8–<1e-7, B 1e-7–<1e-6, C 1e-6–<1e-5, M 1e-5–<1e-4, X >=1e-4 W/m²",
            "channel": "0.1–0.8 nm",
            "electron_contaminated_samples": "excluded",
            "satellite_selection": "Satellite with the largest count of clean long-channel samples in the current archive; one maximum-flux sample per UTC minute.",
            "event_grouping": "Consecutive samples at or above C1.0; intervals separated by at most 10 minutes are merged.",
            "limitations": [
                "This is an X-5 derived threshold catalogue, not the official NOAA flare-event list.",
                "Only the time span currently present in the X-5 archive is covered.",
                "Events below C1.0 are not detected.",
                "Start and end are first and last archived samples above threshold, not official NOAA event onset/end definitions.",
                "No interpolation or background subtraction is applied.",
            ],
        },
        "satellite_selection": selection,
        "summary": {
            "events_total": len(events),
            "class_counts": {key: counts.get(key, 0) for key in ("C", "M", "X")},
            "events_c_or_higher": len(events),
        },
        "events": events,
    }


def main():
    rows, index = load_archive_rows()
    catalog = build_catalog(rows, index)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    temporary = OUT.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(catalog, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(OUT)
    print("GOES flare catalogue:", json.dumps(catalog["summary"], ensure_ascii=False))
    print("Coverage:", json.dumps(catalog["archive_coverage"], ensure_ascii=False))
    print("Satellite:", catalog["satellite_selection"]["selected_satellite"])


if __name__ == "__main__":
    main()
