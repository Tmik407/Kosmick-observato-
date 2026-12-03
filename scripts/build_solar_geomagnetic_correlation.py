#!/usr/bin/env python3
"""Build a cautious event-centred GOES / solar-wind / IMF / Kp association product.

This is descriptive temporal association, not causal attribution. Dst is
collected independently from the Kyoto WDC hourly HAPI dataset.
"""
from __future__ import annotations

import json
import math
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import mean

ROOT = Path("data/global-archive")
TS = ROOT / "timeseries"
FLARES = ROOT / "flares" / "events.json"
OUT = ROOT / "correlations" / "solar-geomagnetic.json"
WINDOWS = (("0-6h", 0, 6), ("6-24h", 6, 24), ("24-48h", 24, 48))


def parse_time(value):
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            return None
        return dt.astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


def number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    value = float(value)
    return value if math.isfinite(value) else None


def load_rows():
    index = json.loads((TS / "index.json").read_text(encoding="utf-8"))
    rows = []
    for day in index.get("days", []):
        for filename in (day.get("files") or [day.get("file")]):
            if filename:
                chunk = json.loads((TS / filename).read_text(encoding="utf-8"))
                if isinstance(chunk, list):
                    rows.extend(chunk)
    return rows, index


def pearson(xs, ys):
    if len(xs) < 3:
        return None
    mx, my = mean(xs), mean(ys)
    dx, dy = [x - mx for x in xs], [y - my for y in ys]
    denom = math.sqrt(sum(x*x for x in dx) * sum(y*y for y in dy))
    return round(sum(x*y for x, y in zip(dx, dy)) / denom, 4) if denom else None


def ranks(values):
    order = sorted(range(len(values)), key=lambda i: values[i])
    result = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i + 1
        while j < len(order) and values[order[j]] == values[order[i]]:
            j += 1
        rank = (i + 1 + j) / 2
        for k in order[i:j]:
            result[k] = rank
        i = j
    return result


def association(xs, ys):
    return {"n": len(xs), "pearson_r": pearson(xs, ys),
            "spearman_rho": pearson(ranks(xs), ranks(ys)) if len(xs) >= 3 else None}


def summarize(values):
    clean = [v for v in values if v is not None]
    if not clean:
        return {"n": 0, "mean": None, "min": None, "max": None}
    return {"n": len(clean), "mean": round(mean(clean), 4),
            "min": round(min(clean), 4), "max": round(max(clean), 4)}


def collect_series(rows):
    wind, mag, kp = [], [], {}
    counts = Counter()
    for row in rows:
        if not isinstance(row, dict):
            continue
        source = row.get("source")
        stamp = parse_time(row.get("time_utc"))
        values = row.get("values") or {}
        if stamp is None or not isinstance(values, dict):
            continue
        if source == "noaa-wind":
            speed = number(values.get("proton_speed"))
            if speed is not None and 0 < speed < 3000:
                wind.append((stamp, speed))
                counts[source] += 1
        elif source == "noaa-mag":
            bz = number(values.get("bz_gsm"))
            if bz is not None and -200 < bz < 200:
                mag.append((stamp, bz))
                counts[source] += 1
        elif source in ("noaa-kp", "gfz-kp"):
            value = number(values.get("Kp", values.get("kp")))
            if value is not None and 0 <= value <= 9:
                # Prefer NOAA where the exact UTC timestamp is shared; GFZ fills gaps.
                old = kp.get(stamp)
                if old is None or (old[1] == "gfz-kp" and source == "noaa-kp"):
                    kp[stamp] = (value, source)
    counts["noaa-kp"] = sum(1 for _, src in kp.values() if src == "noaa-kp")
    counts["gfz-kp"] = sum(1 for _, src in kp.values() if src == "gfz-kp")
    return sorted(wind), sorted(mag), sorted((t, v) for t, (v, _) in kp.items()), dict(counts)


def build(rows, index, flares, generated_at=None):
    wind, mag, kp, source_counts = collect_series(rows)
    events = flares.get("events", [])
    event_rows = []
    for event in events:
        peak_time = parse_time(event.get("peak_time_utc"))
        flux = number(event.get("peak_flux_w_m2"))
        if peak_time is None or flux is None or flux <= 0:
            continue
        result = {"event_id": event.get("event_id"), "peak_time_utc": event.get("peak_time_utc"),
                  "flare_class": event.get("peak_class"), "peak_flux_w_m2": flux,
                  "log10_peak_flux": round(math.log10(flux), 6), "windows": {}}
        for label, start_h, end_h in WINDOWS:
            start, end = peak_time + timedelta(hours=start_h), peak_time + timedelta(hours=end_h)
            ws = [v for t, v in wind if start <= t < end]
            bs = [v for t, v in mag if start <= t < end]
            ks = [v for t, v in kp if start <= t < end]
            result["windows"][label] = {
                "solar_wind_speed_km_s": summarize(ws),
                "imf_bz_gsm_nt": summarize(bs),
                "kp": summarize(ks),
                "kp_max": round(max(ks), 3) if ks else None,
                "imf_bz_min": round(min(bs), 3) if bs else None,
                "solar_wind_speed_max": round(max(ws), 3) if ws else None,
            }
        event_rows.append(result)

    comparisons = {}
    for label, _, _ in WINDOWS:
        pairs = [(e["log10_peak_flux"], e["windows"][label]["kp_max"])
                 for e in event_rows if e["windows"][label]["kp_max"] is not None]
        comparisons[label] = {
            "flare_peak_flux_vs_kp_max": association([p[0] for p in pairs], [p[1] for p in pairs]),
            "flare_peak_flux_vs_minimum_bz": association(
                [e["log10_peak_flux"] for e in event_rows if e["windows"][label]["imf_bz_min"] is not None],
                [e["windows"][label]["imf_bz_min"] for e in event_rows if e["windows"][label]["imf_bz_min"] is not None]),
            "flare_peak_flux_vs_solar_wind_speed_max": association(
                [e["log10_peak_flux"] for e in event_rows if e["windows"][label]["solar_wind_speed_max"] is not None],
                [e["windows"][label]["solar_wind_speed_max"] for e in event_rows if e["windows"][label]["solar_wind_speed_max"] is not None]),
            "events_with_kp": len(pairs),
        }
    first = min((parse_time(e["peak_time_utc"]) for e in event_rows), default=None)
    last = max((parse_time(e["peak_time_utc"]) for e in event_rows), default=None)
    return {
        "schema_version": "1.0", "project": "X-5 GLOBAL SPACE DATA ARCHIVE",
        "product": "Event-centred GOES / solar-wind / IMF / Kp temporal association",
        "generated_at_utc": (generated_at or datetime.now(timezone.utc)).isoformat().replace("+00:00", "Z"),
        "coverage": {"archive_days": index.get("total_days", 0),
                     "archive_samples": index.get("total_samples", 0),
                     "first_flare_peak_utc": first.isoformat().replace("+00:00", "Z") if first else None,
                     "last_flare_peak_utc": last.isoformat().replace("+00:00", "Z") if last else None,
                     "flare_events_analysed": len(event_rows),
                     "source_samples_used": source_counts},
        "sources": {"goes": "X-5 derived event catalogue from NOAA GOES 0.1–0.8 nm long-channel samples",
                    "solar_wind": "NOAA SWPC RTSW proton_speed (km/s)",
                    "imf": "NOAA SWPC RTSW bz_gsm (nT)",
                    "kp": "NOAA SWPC Kp, GFZ Kp used only to fill timestamps missing from NOAA"},
        "methodology": {
            "windows_after_flare_peak": [{"label": label, "start_hours": a, "end_hours": b} for label, a, b in WINDOWS],
            "matching": "Each GOES event peak is used as the anchor. Measurements are summarized in forward, half-open UTC windows. Kp observations are retained at their native 3-hour cadence; no interpolation.",
            "correlation": "Pearson and Spearman coefficients are descriptive event-level associations between log10 GOES peak flux and the maximum Kp, minimum IMF Bz GSM, or maximum solar-wind speed in each window.",
            "quality": "Only finite numeric values within broad physical bounds are included. NOAA Kp is preferred over GFZ at identical timestamps.",
            "limitations": [
                "Temporal association is not evidence that a flare caused a geomagnetic storm.",
                "CME transit, coronal-hole high-speed streams, solar-wind coupling and prior geomagnetic conditions can dominate storm timing and intensity.",
                "The archive is short and uneven: solar-wind and IMF observations are not present for every archived day.",
                "Kp is a 3-hour index and is not interpolated to one-minute resolution.",
                "Correlation coefficients are suppressed when fewer than three event windows have paired values; small samples are exploratory only.",
                "The GOES event list itself is threshold-derived by X-5, not the official NOAA flare-event catalogue."
            ]
        },
        "dst": {"state": "pending", "message": "Dst se vyhodnocuje samostatně v rekonstrukčním modulu Kyoto WDC."},
        "correlations": comparisons, "events": event_rows
    }


def main():
    rows, index = load_rows()
    flares = json.loads(FLARES.read_text(encoding="utf-8"))
    result = build(rows, index, flares)
    dst_rows = [r for r in rows if r.get("source") == "kyoto-dst"]
    dst_rows.sort(key=lambda r: r.get("time_utc", ""))
    dst_values = [number((r.get("values") or {}).get("dst_nt")) for r in dst_rows]
    dst_values = [v for v in dst_values if v is not None]
    if dst_values:
        result["dst"] = {
            "state": "available",
            "source": "WDC Kyoto / hour_dst",
            "samples": len(dst_values),
            "latest_time_utc": dst_rows[-1].get("time_utc"),
            "latest_dst_nt": dst_values[-1],
            "minimum_dst_nt_in_archive": min(dst_values),
            "analysis_page": "global-space-data-dst.html",
            "note": "Storm reconstruction and aligned correlations are calculated in the dedicated Dst analysis product."
        }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(OUT)
    print("Solar/geomagnetic association:", json.dumps(result["coverage"], ensure_ascii=False))
    print("Correlation windows:", json.dumps(result["correlations"], ensure_ascii=False))


if __name__ == "__main__":
    main()
