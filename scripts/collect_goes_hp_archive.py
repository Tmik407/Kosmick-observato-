#!/usr/bin/env python3
"""Archive GOES-18/19 Hp magnetometer samples and conservative paired-change candidates."""
from __future__ import annotations
import datetime as dt
import bisect
import json
import urllib.request
from pathlib import Path

ROOT=Path("data/global-archive")
ARCHIVE=ROOT/"timeseries"
OUT=ROOT/"goes-substorm-events.json"
ENDPOINTS={
 "goes-19":"https://services.swpc.noaa.gov/json/goes/primary/magnetometers-7-day.json",
 "goes-18":"https://services.swpc.noaa.gov/json/goes/secondary/magnetometers-7-day.json",
}

def fetch(url):
 req=urllib.request.Request(url,headers={"User-Agent":"X-5-Global-Space-Data-Archive/1.0","Accept":"application/json"})
 with urllib.request.urlopen(req,timeout=25) as response:
  return json.load(response)

def parse_time(row):
 raw=row.get("time_tag") or row.get("time") or row.get("timestamp")
 if not raw:return None
 try:
  value=dt.datetime.fromisoformat(str(raw).replace("Z","+00:00"))
  if value.tzinfo is None:value=value.replace(tzinfo=dt.timezone.utc)
  return value.astimezone(dt.timezone.utc)
 except (TypeError,ValueError):return None

def number(value):
 try:
  result=float(value)
  return result if result==result and abs(result)!=float("inf") else None
 except (TypeError,ValueError):return None

def normalize(payload,source):
 if not isinstance(payload,list) or not payload or not isinstance(payload[0],dict):
  raise ValueError(f"{source}: NOAA returned unexpected magnetometer schema")
 rows=[]
 for row in payload:
  stamp=parse_time(row);hp=number(row.get("Hp"))
  if stamp and hp is not None:
   rows.append({"time":stamp,"hp":hp,"raw":row})
 return sorted(rows,key=lambda x:x["time"])

def delta_events(rows):
 result=[]
 window=[]
 min_gap=dt.timedelta(minutes=12)
 max_gap=dt.timedelta(minutes=25)
 for current in rows:
  cutoff=current["time"]-max_gap
  while window and window[0]["time"]<cutoff:
   window.pop(0)
  eligible=[p for p in window if current["time"]-p["time"]>=min_gap]
  if eligible:
   previous=eligible[-1]
   change=current["hp"]-previous["hp"]
   if abs(change)>=5:
    result.append({"time_utc":current["time"],"delta_hp_nt":round(change,3),
     "hp_before_nt":round(previous["hp"],3),"hp_after_nt":round(current["hp"],3),
     "interval_minutes":round((current["time"]-previous["time"]).total_seconds()/60,1)})
  window.append(current)
 return result

def write_json(path,data):
 path.parent.mkdir(parents=True,exist_ok=True)
 temp=path.with_name(path.name+".tmp")
 temp.write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
 temp.replace(path)

def archive_samples(source,rows):
 grouped={}
 for item in rows:
  stamp=item["time"];day=stamp.date().isoformat()
  sample={"source":source,"time_utc":stamp.isoformat().replace("+00:00","Z"),
   "values":{"Hp":item["hp"],"satellite":"GOES-19" if source=="goes-19-hp" else "GOES-18","instrument":"GOES magnetometer","provider":"NOAA SWPC"}}
  grouped.setdefault(day,[]).append(sample)
 additions=0
 ARCHIVE.mkdir(parents=True,exist_ok=True)
 for day,samples in grouped.items():
  path=ARCHIVE/f"{day}.json"
  records=json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
  existing={(r.get("source"),r.get("time_utc"),r.get("values",{}).get("Hp")) for r in records}
  for sample in samples:
   key=(sample["source"],sample["time_utc"],sample["values"]["Hp"])
   if key not in existing:
    records.append(sample);existing.add(key);additions+=1
  records.sort(key=lambda r:(r.get("time_utc",""),r.get("source","")))
  write_json(path,records)
 return additions

def rebuild_index():
 grouped={}
 for path in ARCHIVE.glob("????-??-??*.json"):
  if path.name=="index.json":continue
  day=path.name[:10]
  if len(day)==10:grouped.setdefault(day,[]).append(path)
 days=[]
 for day,paths in sorted(grouped.items()):
  paths.sort(key=lambda p:(0 if p.name==f"{day}.json" else 1,p.name))
  counts={};total=0
  for path in paths:
   rows=json.loads(path.read_text(encoding="utf-8"));total+=len(rows)
   for row in rows:counts[row["source"]]=counts.get(row["source"],0)+1
  entry={"date":day,"samples":total,"sources":counts}
  if len(paths)==1:entry["file"]=paths[0].name
  else:entry["files"]=[p.name for p in paths]
  days.append(entry)
 index={"schema_version":"1.0","project":"X-5 GLOBAL SPACE DATA ARCHIVE",
  "updated_at_utc":dt.datetime.now(dt.timezone.utc).isoformat(),"days":days,
  "total_days":len(days),"total_samples":sum(d["samples"] for d in days)}
 write_json(ARCHIVE/"index.json",index)
 return index

def load_context_series(index, days=8):
 series={"noaa-mag":[],"noaa-kp":[],"gfz-kp":[],"kyoto-dst":[]}
 for day in index.get("days",[])[-days:]:
  names=day.get("files") or ([day["file"]] if day.get("file") else [])
  for name in names:
   path=ARCHIVE/name
   if not path.exists():continue
   try:records=json.loads(path.read_text(encoding="utf-8"))
   except (OSError,ValueError):continue
   for row in records:
    source=row.get("source")
    if source not in series:continue
    stamp=parse_time({"time_tag":row.get("time_utc")})
    values=row.get("values") or {}
    if stamp and isinstance(values,dict):series[source].append((stamp,values))
 for source in series:
  series[source].sort(key=lambda item:item[0])
 return series

def nearest_context(rows, target, tolerance_minutes):
 if not rows:return None
 times=[item[0] for item in rows]
 pos=bisect.bisect_left(times,target)
 choices=rows[max(0,pos-1):min(len(rows),pos+1)]
 if not choices:return None
 stamp,values=min(choices,key=lambda item:abs((item[0]-target).total_seconds()))
 seconds=abs((stamp-target).total_seconds())
 if seconds>tolerance_minutes*60:return None
 return {"time_utc":stamp.isoformat().replace("+00:00","Z"),
  "offset_minutes":round((stamp-target).total_seconds()/60,1),"values":values}

def add_geomagnetic_context(candidates,index):
 series=load_context_series(index)
 counts={"with_imf":0,"with_kp":0,"with_dst":0,"all_three":0}
 for event in candidates:
  target=parse_time({"time_tag":event["event_time_utc"]})
  mag_rows=[item for item in series["noaa-mag"] if item[1].get("active") is True]
  mag=nearest_context(mag_rows,target,30)
  kp=nearest_context(series["noaa-kp"],target,180) or nearest_context(series["gfz-kp"],target,180)
  dst=nearest_context(series["kyoto-dst"],target,90)
  values=(mag or {}).get("values",{})
  bz=number(values.get("bz_gsm"))
  kp_value=number((kp or {}).get("values",{}).get("Kp"))
  dst_value=number((dst or {}).get("values",{}).get("dst_nt"))
  if mag:counts["with_imf"]+=1
  if kp:counts["with_kp"]+=1
  if dst:counts["with_dst"]+=1
  if mag and kp and dst:counts["all_three"]+=1
  checks=[]
  if bz is not None:checks.append(bz<=-5)
  if kp_value is not None:checks.append(kp_value>=4)
  if dst_value is not None:checks.append(dst_value<=-30)
  if len(checks)<2:
   state="insufficient_context"
   label="nedostatek kontextových dat"
  elif sum(checks)>=2:
   state="context_supports_activity"
   label="kontext podporuje geomagnetickou aktivitu"
  else:
   state="context_not_supportive"
   label="kontext aktivitu výrazně nepodporuje"
  event["geomagnetic_context"]={"state":state,"label_cs":label,
   "imf":mag,"kp":kp,"dst":dst,
   "indicators":{"bz_gsm_nt":bz,"kp":kp_value,"dst_nt":dst_value},
   "thresholds":{"southward_bz_gsm_nt_lte":-5,"kp_gte":4,"dst_nt_lte":-30},
   "note":"Kontextové porovnání v tolerančních oknech; není potvrzením subbouře."}
 return counts

def main():
 now=dt.datetime.now(dt.timezone.utc)
 normalized={source:normalize(fetch(url),source) for source,url in ENDPOINTS.items()}
 added=archive_samples("goes-19-hp",normalized["goes-19"])
 added+=archive_samples("goes-18-hp",normalized["goes-18"])
 events={source:delta_events(rows) for source,rows in normalized.items()}
 candidates=[]
 for source18 in events["goes-18"]:
  nearest=min(events["goes-19"],key=lambda e:abs((e["time_utc"]-source18["time_utc"]).total_seconds()),default=None)
  if nearest and abs((nearest["time_utc"]-source18["time_utc"]).total_seconds())<=300:
   candidates.append({"event_time_utc":max(source18["time_utc"],nearest["time_utc"]).isoformat().replace("+00:00","Z"),
    "classification":"paired_hp_change_candidate","confirmed_substorm":False,
    "time_difference_seconds":int(abs((nearest["time_utc"]-source18["time_utc"]).total_seconds())),
    "goes_18":{k:v for k,v in source18.items() if k!="time_utc"},
    "goes_19":{k:v for k,v in nearest.items() if k!="time_utc"},
    "screening":{"threshold_abs_delta_hp_nt":5,"interval_minutes_min":12,"interval_minutes_max":25,"pair_window_seconds":300}})
 candidates.sort(key=lambda e:e["event_time_utc"])
 index=rebuild_index()
 context_counts=add_geomagnetic_context(candidates,index)
 status_path=ROOT/"latest-status.json"
 if status_path.exists():
  status=json.loads(status_path.read_text(encoding="utf-8"))
  archive_status=status.setdefault("timeseries_archive",{})
  archive_status.update({"total_days":index["total_days"],"total_samples":index["total_samples"],
   "index_updated_at_utc":index["updated_at_utc"]})
  write_json(status_path,status)
 result={"schema_version":"1.0","project":"X-5 GLOBAL SPACE DATA ARCHIVE",
  "category":"GOES SUBSTORM EVENTS X-5","updated_at_utc":now.isoformat(),
  "sources":[{"id":"goes-18-hp","provider":"NOAA SWPC","endpoint":ENDPOINTS["goes-18"],"nominal_resolution":"1 minute"},
   {"id":"goes-19-hp","provider":"NOAA SWPC","endpoint":ENDPOINTS["goes-19"],"nominal_resolution":"1 minute"}],
  "coverage_hours":168,"methodology":{"description":"Screening candidates from paired GOES Hp changes; not an official NOAA substorm catalogue.",
   "single_satellite_threshold_abs_delta_hp_nt":5,"comparison_interval_minutes":[12,25],"pair_window_seconds":300,
   "confirmation":"No candidate is labelled a confirmed substorm. Independent ground magnetometers and geomagnetic context are required."},
  "summary":{"goes_18_samples":len(normalized["goes-18"]),"goes_19_samples":len(normalized["goes-19"]),
   "goes_18_change_events":len(events["goes-18"]),"goes_19_change_events":len(events["goes-19"]),
   "paired_candidates":len(candidates),"new_timeseries_samples_archived":added,
   "timeseries_total_samples":index["total_samples"],"timeseries_total_days":index["total_days"],
   "context_with_imf":context_counts["with_imf"],"context_with_kp":context_counts["with_kp"],
   "context_with_dst":context_counts["with_dst"],"context_all_three":context_counts["all_three"]},
  "geomagnetic_context_method":{"sources":["NOAA SWPC IMF GSM","NOAA Kp (GFZ fallback)","WDC Kyoto Dst"],"tolerances_minutes":{"imf":30,"kp":180,"dst":90},"classification":"Context only; no event is confirmed as a substorm."},"events":candidates}
 write_json(OUT,result)
 print("GOES Hp archive OK:",result["summary"])

if __name__=="__main__":main()
