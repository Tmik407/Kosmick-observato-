#!/usr/bin/env python3
"""One-shot historical Kyoto Dst backfill. Writes isolated yearly files; never touches rolling archive."""
from __future__ import annotations
import argparse, datetime as dt, json, time, urllib.parse, urllib.request
from pathlib import Path
from collect_kyoto_dst import parse_hapi_json

BASE=Path("data/global-archive/geomagnetic/dst-historical")
ENDPOINT="https://wdc.kugi.kyoto-u.ac.jp/hapi/data"

def fetch_year(year):
    start=f"{year}-01-01T00:00:00Z"
    # The current UTC year is incomplete: never request data beyond the present.
    now=dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    stop=(now if year==now.year else dt.datetime(year+1,1,1,tzinfo=dt.timezone.utc))
    stop=stop.isoformat().replace("+00:00","Z")
    query=urllib.parse.urlencode({"dataset":"hour_dst","start":start,"stop":stop,"format":"json"})
    req=urllib.request.Request(ENDPOINT+"?"+query,headers={"User-Agent":"X5-Historical-Dst-Backfill/1.0","Accept":"application/json"})
    with urllib.request.urlopen(req,timeout=90) as response:
        raw=response.read(12*1024*1024+1)
        if response.status!=200: raise RuntimeError(f"Kyoto HTTP {response.status} for {year}")
    if len(raw)>12*1024*1024: raise RuntimeError(f"Response too large for {year}")
    payload=json.loads(raw.decode("utf-8-sig"))
    status=payload.get("status",{})
    if isinstance(status,dict) and status.get("code") not in (None,1200):
        raise RuntimeError(f"Kyoto HAPI status for {year}: {status}")
    rows=parse_hapi_json(payload)
    # Compact records: [UTC centre timestamp, Dst nT or null, versionCode]
    records=[[r["time_utc"],r["values"]["dst_nt"],r["values"]["version_code"]] for r in rows]
    valid=sum(v is not None for _,v,_ in records)
    target=BASE/f"{year}.json"
    target.parent.mkdir(parents=True,exist_ok=True)
    doc={"schema_version":"1.0","year":year,"source":"WDC Kyoto HAPI hour_dst (Best Available)","doi":"10.17593/14515-74000","records":records,"summary":{"records":len(records),"valid":valid,"missing":len(records)-valid}}
    target.write_text(json.dumps(doc,separators=(",",":"),ensure_ascii=False)+"\n",encoding="utf-8")
    return doc["summary"]

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--start-year",type=int,default=2003)
    p.add_argument("--end-year",type=int,default=2026)
    p.add_argument("--pause",type=float,default=1.0)
    a=p.parse_args()
    current=dt.datetime.now(dt.timezone.utc).year
    if a.start_year<1957 or a.end_year<a.start_year or a.end_year>current:
        p.error("Years must satisfy 1957 <= start <= end <= current UTC year")
    results=[]
    for year in range(a.start_year,a.end_year+1):
        try:
            result=fetch_year(year); results.append({"year":year,**result,"state":"ok"})
            print(json.dumps(results[-1]),flush=True)
        except Exception as exc:
            results.append({"year":year,"state":"error","error":str(exc)})
            print(json.dumps(results[-1]),flush=True)
            raise
        time.sleep(max(0,a.pause))
    status={"schema_version":"1.0","source":"WDC Kyoto HAPI hour_dst","doi":"10.17593/14515-74000","start_year":a.start_year,"end_year":a.end_year,"completed_at_utc":dt.datetime.now(dt.timezone.utc).isoformat().replace("+00:00","Z"),"years":results,"total_records":sum(x.get("records",0) for x in results),"valid_records":sum(x.get("valid",0) for x in results)}
    BASE.mkdir(parents=True,exist_ok=True)
    (BASE/"status.json").write_text(json.dumps(status,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({"complete":True,"total_records":status["total_records"],"valid_records":status["valid_records"]}))
if __name__=="__main__": main()
