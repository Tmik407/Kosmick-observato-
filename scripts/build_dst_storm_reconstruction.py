#!/usr/bin/env python3
"""Build event-centred Dst storm reconstruction and aligned index comparisons."""
from __future__ import annotations

import json
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import mean

ROOT = Path("data/global-archive")
TS = ROOT / "timeseries"
OUT = ROOT / "geomagnetic" / "dst-analysis.json"
FLARES = ROOT / "flares" / "events.json"


def parse_time(value):
    try:
        stamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if stamp.tzinfo is None:
            return None
        return stamp.astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


def num(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    value = float(value)
    return value if math.isfinite(value) else None


def load_archive():
    index = json.loads((TS / "index.json").read_text(encoding="utf-8"))
    by_source = {}
    for day in index.get("days", []):
        for filename in (day.get("files") or [day.get("file")]):
            if not filename:
                continue
            rows = json.loads((TS / filename).read_text(encoding="utf-8"))
            for row in rows:
                by_source.setdefault(row.get("source"), []).append(row)
    return index, by_source


def pearson(xs, ys):
    if len(xs) < 3:
        return None
    mx, my = mean(xs), mean(ys)
    dx, dy = [x-mx for x in xs], [y-my for y in ys]
    den = math.sqrt(sum(x*x for x in dx) * sum(y*y for y in dy))
    return round(sum(x*y for x,y in zip(dx,dy))/den, 4) if den else None


def ranks(values):
    order = sorted(range(len(values)), key=lambda i: values[i])
    out = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i + 1
        while j < len(order) and values[order[j]] == values[order[i]]:
            j += 1
        rank = (i + 1 + j) / 2
        for k in order[i:j]:
            out[k] = rank
        i = j
    return out


def correlation(xs, ys):
    return {"n": len(xs), "pearson_r": pearson(xs, ys),
            "spearman_rho": pearson(ranks(xs), ranks(ys)) if len(xs) >= 3 else None}


def make_series(by_source):
    dst, bz, wind, kp = {}, {}, {}, {}
    for row in by_source.get("kyoto-dst", []):
        t = parse_time(row.get("time_utc")); v = num((row.get("values") or {}).get("dst_nt"))
        if t and v is not None and -2000 <= v <= 1000:
            # Kyoto HAPI timestamps hourly means at HH:29:30 UTC (centre of interval).
            # Normalize only the join key to the corresponding UTC hour.
            dst[t.replace(minute=0, second=0, microsecond=0)] = v
    for row in by_source.get("noaa-mag", []):
        t = parse_time(row.get("time_utc")); v = num((row.get("values") or {}).get("bz_gsm"))
        if t and v is not None:
            bz.setdefault(t.replace(minute=0, second=0, microsecond=0), []).append(v)
    for row in by_source.get("noaa-wind", []):
        t = parse_time(row.get("time_utc")); v = num((row.get("values") or {}).get("proton_speed"))
        if t and v is not None and 0 < v < 3000:
            wind.setdefault(t.replace(minute=0, second=0, microsecond=0), []).append(v)
    for source in ("noaa-kp", "gfz-kp"):
        for row in by_source.get(source, []):
            t = parse_time(row.get("time_utc")); v = num((row.get("values") or {}).get("Kp", (row.get("values") or {}).get("kp")))
            if t and v is not None and 0 <= v <= 9:
                key = t.replace(minute=0, second=0, microsecond=0)
                if key not in kp or source == "noaa-kp":
                    kp[key] = v
    hourly_bz = {t: mean(vals) for t, vals in bz.items() if vals}
    hourly_wind = {t: mean(vals) for t, vals in wind.items() if vals}
    return dict(sorted(dst.items())), hourly_bz, hourly_wind, kp


def storms_from_dst(dst, threshold=-50, max_gap_hours=3):
    points = [(t,v) for t,v in dst.items() if v <= threshold]
    if not points:
        return []
    groups, current = [], [points[0]]
    for point in points[1:]:
        if point[0] - current[-1][0] <= timedelta(hours=max_gap_hours):
            current.append(point)
        else:
            groups.append(current); current = [point]
    groups.append(current)
    storms = []
    for group in groups:
        peak_t, peak_v = min(group, key=lambda x:x[1])
        if peak_v <= -250: level = "Superbouře"
        elif peak_v <= -100: level = "Silná"
        else: level = "Střední"
        storms.append({
            "start_utc": group[0][0].isoformat().replace("+00:00","Z"),
            "last_below_threshold_utc": group[-1][0].isoformat().replace("+00:00","Z"),
            "minimum_time_utc": peak_t.isoformat().replace("+00:00","Z"),
            "minimum_dst_nt": peak_v, "threshold_nt": threshold, "level": level,
            "below_threshold_hours": len(group),
            "below_threshold_span_hours": round((group[-1][0]-group[0][0]).total_seconds()/3600,1)
        })
    return storms


def build(index, by_source, flare_data, status):
    dst,bz,wind,kp=make_series(by_source)
    stamps=sorted(dst)
    aligned={"dst_vs_imf_bz_hourly_mean":([],[]),
             "dst_vs_solar_wind_hourly_mean":([],[]),
             "dst_vs_kp_nearest_3h":([],[])}
    aligned_rows=[]
    for t,d in dst.items():
        rec={"time_utc":t.isoformat().replace("+00:00","Z"),"dst_nt":d,
             "imf_bz_gsm_hourly_mean_nt":bz.get(t),
             "solar_wind_speed_hourly_mean_km_s":wind.get(t),
             "kp_nearest":None,"kp_offset_minutes":None}
        if t in bz:
            aligned["dst_vs_imf_bz_hourly_mean"][0].append(bz[t]);aligned["dst_vs_imf_bz_hourly_mean"][1].append(d)
        if t in wind:
            aligned["dst_vs_solar_wind_hourly_mean"][0].append(wind[t]);aligned["dst_vs_solar_wind_hourly_mean"][1].append(d)
        candidates=[(abs((kt-t).total_seconds()),kt,val) for kt,val in kp.items() if abs((kt-t).total_seconds())<=5400]
        if candidates:
            delta,kt,val=min(candidates)
            rec["kp_nearest"]=val;rec["kp_offset_minutes"]=round((kt-t).total_seconds()/60)
            aligned["dst_vs_kp_nearest_3h"][0].append(val);aligned["dst_vs_kp_nearest_3h"][1].append(d)
        aligned_rows.append(rec)
    stats={}
    for name,(xs,ys) in aligned.items():
        stats[name]={"n":len(xs),"pearson_r":pearson(xs,ys),"spearman_rho":pearson(ranks(xs),ranks(ys)) if len(xs)>=3 else None}
    storms=storms_from_dst(dst)
    flares=[]
    for event in flare_data.get("events",[]):
        peak=parse_time(event.get("peak_time_utc"))
        if not peak: continue
        item={"event_id":event.get("event_id"),"flare_class":event.get("peak_class"),"peak_time_utc":event.get("peak_time_utc"),"dst_windows":{}}
        for label,h1,h2 in (("0-24h",0,24),("24-48h",24,48),("48-72h",48,72)):
            vals=[v for t,v in dst.items() if peak+timedelta(hours=h1)<=t<peak+timedelta(hours=h2)]
            item["dst_windows"][label]={"n":len(vals),"minimum_dst_nt":min(vals) if vals else None,"mean_dst_nt":round(mean(vals),2) if vals else None}
        flares.append(item)
    recent=[{"time_utc":t.isoformat().replace("+00:00","Z"),"dst_nt":dst[t]} for t in stamps[-24*45:]]
    return {
        "schema_version":"1.0","project":"X-5 GLOBAL SPACE DATA ARCHIVE",
        "generated_at_utc":datetime.now(timezone.utc).isoformat().replace("+00:00","Z"),
        "source":{"institution":"World Data Center for Geomagnetism, Kyoto University","dataset_id":"hour_dst","title":"Dst Index (Best Available, 1-hour)","doi":"10.17593/14515-74000","resolution":"1 hour"},
        "coverage":{"archive_days":index.get("total_days",0),"archive_samples":index.get("total_samples",0),
                    "dst_samples":len(dst),"dst_first_utc":stamps[0].isoformat().replace("+00:00","Z") if stamps else None,
                    "dst_last_utc":stamps[-1].isoformat().replace("+00:00","Z") if stamps else None,
                    "dst_status_updated":status.get("checked_at_utc")},
        "methodology":{"storm_threshold_dst_nt":-50,"storm_gap_merge_hours":3,
          "storm_levels":"Střední: -50 až -99 nT; Silná: -100 až -249 nT; Superbouře: <= -250 nT. Operational thresholds for this X-5 summary, not an official alert scale.",
          "alignment":"Dst hourly values are joined to the mean of NOAA minute samples within the same UTC hour. Kp is nearest within ±90 minutes. Missing pairs are excluded; no interpolation.",
          "caveats":["Dst best-available data can be quicklook, provisional or final and may be revised; check provider status before publication.",
                     "The storm grouping is a transparent threshold-based summary, not an official storm catalogue.",
                     "A temporal correlation does not establish causation; solar-wind coupling, CME structure, prior conditions and high-speed streams matter.",
                     "Flare-centred windows are descriptive only; many geomagnetic storms are not caused by the flare peak used as the time anchor.",
                     "The current Dst archive is limited to the rolling collection window; a full 1957-present historical backfill is not performed automatically."]},
        "latest_dst_nt":dst[stamps[-1]] if stamps else None,
        "minimum_dst_nt_in_archive":min(dst.values()) if dst else None,
        "storms":storms,"aligned_correlations":stats,"aligned_hourly":aligned_rows[-24*14:],
        "recent_dst":recent,"flare_followups":flares,
        "dst_collection_status":status
    }


def main():
    index,by_source=load_archive()
    status=json.loads((ROOT/"geomagnetic"/"dst-status.json").read_text(encoding="utf-8"))
    flares=json.loads(FLARES.read_text(encoding="utf-8"))
    result=build(index,by_source,flares,status)
    OUT.parent.mkdir(parents=True,exist_ok=True)
    OUT.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({"dst_samples":result["coverage"]["dst_samples"],"storms":len(result["storms"]),"correlations":result["aligned_correlations"]},ensure_ascii=False))


if __name__=="__main__":
    main()
