#!/usr/bin/env python3
"""Archive Kyoto WDC hourly Dst index for Observatory X-5 (UTC, no interpolation)."""
import json, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError

OUT=Path("dst-history.json")
URL="https://wdc.kugi.kyoto-u.ac.jp/hapi/data"

def iso(d):
    return d.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00","Z")

def fetch(start,end):
    from urllib.parse import urlencode
    params={"dataset":"hour_dst","start":iso(start),"stop":iso(end),"format":"json"}
    req=urllib.request.Request(URL+"?"+urlencode(params),headers={"User-Agent":"Kosmicka-Observator-X5/1.0","Cache-Control":"no-cache"})
    try:
        with urllib.request.urlopen(req,timeout=30) as r:
            return json.loads(r.read().decode("utf-8"))
    except HTTPError as exc:
        detail=exc.read().decode("utf-8","replace")[:1000]
        raise RuntimeError(f"Kyoto HAPI HTTP {exc.code}: {detail}") from exc

def main():
    now=datetime.now(timezone.utc)
    start=now-timedelta(days=90)
    rows=[]
    cursor=start
    while cursor < now+timedelta(hours=1):
        stop=min(cursor+timedelta(days=14),now+timedelta(hours=1))
        payload=fetch(cursor,stop)
        for item in payload.get("data",[]):
            try:
                if isinstance(item,list):
                    stamp,value=item[0],item[1]
                else:
                    stamp=item.get("Time",item.get("time"))
                    value=item.get("dstValue",item.get("dst"))
                t=datetime.fromisoformat(str(stamp).replace("Z","+00:00"))
                if t.tzinfo is None:t=t.replace(tzinfo=timezone.utc)
                value=float(value)
                if value in (99999,9999,-9999,-999.9) or not (-5000 < value < 5000):continue
                rows.append({"t":int(t.timestamp()*1000),"dst_nt":value})
            except (ValueError,TypeError,IndexError,KeyError):
                continue
        cursor=stop
    old=[]
    if OUT.exists():
        try:old=json.loads(OUT.read_text(encoding="utf-8")).get("rows",[])
        except (OSError,json.JSONDecodeError):old=[]
    merged={int(r["t"]):{"t":int(r["t"]),"dst_nt":float(r["dst_nt"])} for r in old if isinstance(r,dict) and r.get("t") is not None and r.get("dst_nt") is not None}
    merged.update({r["t"]:r for r in rows})
    cutoff=int(start.timestamp()*1000)
    kept=sorted((r for t,r in merged.items() if t>=cutoff),key=lambda r:r["t"])
    if not kept:raise RuntimeError("Kyoto HAPI returned no valid Dst rows; refusing to overwrite archive")
    latest=kept[-1]
    result={"source":"WDC Kyoto HAPI hour_dst","updated_utc":iso(now),"last_measurement_utc":datetime.fromtimestamp(latest["t"]/1000,timezone.utc).isoformat().replace("+00:00","Z"),"records":len(kept),"retention_days":90,"sampling_interval_minutes":60,"interpolation":False,"rows":kept}
    tmp=OUT.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(result,separators=(",",":"))+"\n",encoding="utf-8")
    tmp.replace(OUT)
    age=(now-datetime.fromtimestamp(latest["t"]/1000,timezone.utc)).total_seconds()/3600
    print(f"DST archive OK: {len(kept)} hourly records; latest age {age:.2f} h; file {OUT.stat().st_size} bytes")
    if age>4:raise RuntimeError(f"Latest Dst measurement is stale ({age:.1f} h)")

if __name__=="__main__":main()
