#!/usr/bin/env python3
"""Build a transparent historical Dst storm atlas with recovery estimates."""
from __future__ import annotations
import datetime as dt,json,math
from pathlib import Path
from statistics import mean
ROOT=Path("data/global-archive/geomagnetic/dst-historical")
OUT=ROOT/"atlas.json"
UTC=dt.timezone.utc

def stamp(v):
    try:
        x=dt.datetime.fromisoformat(v.replace("Z","+00:00"))
        return x.astimezone(UTC)
    except Exception:return None

def load():
    status=json.loads((ROOT/"status.json").read_text(encoding="utf-8"))
    rows=[]
    for y in range(status["start_year"],status["end_year"]+1):
        p=ROOT/f"{y}.json"
        if not p.exists(): raise FileNotFoundError(f"Missing historical year file: {p}")
        d=json.loads(p.read_text(encoding="utf-8"))
        for t,v,version in d["records"]:
            x=stamp(t)
            if x and isinstance(v,(int,float)) and math.isfinite(v) and -2000<=v<=1000:
                rows.append((x,float(v),version))
    return status,sorted(rows)

def make_events(rows,threshold=-50,recovery_level=-30,recovery_hours=6,merge_gap=24):
    active=[r for r in rows if r[1]<=threshold]
    if not active:return []
    groups=[];g=[active[0]]
    for r in active[1:]:
        if (r[0]-g[-1][0]).total_seconds()<=merge_gap*3600:g.append(r)
        else:groups.append(g);g=[r]
    groups.append(g)
    events=[]
    all_times=[r[0] for r in rows]
    lookup={t:v for t,v,_ in rows}
    for i,g in enumerate(groups):
        start=g[0][0]
        peak=min(g,key=lambda r:r[1])
        peak_t,peak_v=peak[0],peak[1]
        last=g[-1][0]
        next_start=groups[i+1][0][0] if i+1<len(groups) else (all_times[-1]+dt.timedelta(hours=1))
        recovery=None; streak=0
        t=last+dt.timedelta(hours=1)
        while t<next_start:
            v=lookup.get(t)
            if v is not None and v>=recovery_level:
                streak+=1
                if streak>=recovery_hours:
                    recovery=t-dt.timedelta(hours=recovery_hours-1);break
            else:streak=0
            t+=dt.timedelta(hours=1)
        if peak_v<=-250:category="Superbouře"
        elif peak_v<=-100:category="Silná"
        else:category="Střední"
        vals=[v for t,v,_ in rows if start<=t<=last]
        events.append({"start_utc":start.isoformat().replace("+00:00","Z"),"peak_time_utc":peak_t.isoformat().replace("+00:00","Z"),"minimum_dst_nt":peak_v,"last_below_minus50_utc":last.isoformat().replace("+00:00","Z"),"recovery_confirmed_utc":recovery.isoformat().replace("+00:00","Z") if recovery else None,"recovery_definition":"first hour of 6 consecutive hourly Dst values >= -30 nT after last <= -50 nT","duration_below_threshold_hours":len(g),"span_hours":round((last-start).total_seconds()/3600,1),"mean_dst_during_threshold_nt":round(mean(vals),2),"category_x5":category,"threshold_nt":threshold,"merge_gap_hours":merge_gap})
    return events

def main():
    status,rows=load()
    events=make_events(rows)
    valid=len(rows); start=rows[0][0] if rows else None; end=rows[-1][0] if rows else None
    years=status["end_year"]-status["start_year"]+1
    expected=years*365.2425*24
    doc={"schema_version":"1.0","project":"X-5 Historical Geomagnetic Storm Atlas","generated_at_utc":dt.datetime.now(UTC).isoformat().replace("+00:00","Z"),"source":{"institution":"World Data Center for Geomagnetism, Kyoto University","dataset_id":"hour_dst","processing":"Best Available; versionCode retained in yearly source files","doi":"10.17593/14515-74000"},"coverage":{"start_year":status["start_year"],"end_year":status["end_year"],"first_record_utc":start.isoformat().replace("+00:00","Z") if start else None,"last_record_utc":end.isoformat().replace("+00:00","Z") if end else None,"valid_hourly_records":valid,"expected_hours_approx":round(expected),"coverage_percent_approx":round(100*valid/expected,2) if expected else None,"year_files":years},"methodology":{"event_threshold_dst_nt":-50,"merge_gap_hours":24,"recovery_threshold_dst_nt":-30,"recovery_confirmation_hours":6,"categories":"Střední −50 až −99 nT; silná −100 až −249 nT; superbouře ≤ −250 nT. Interní souhrnná kategorizace X-5, nikoli oficiální výstražná stupnice.","caveats":["Dst Best Available může kombinovat real-time, provisional a final hodnoty; poskytovatel může historická data revidovat.","Bouře jsou detekovány prahovou metodou a sloučeny, pokud mezera mezi hodinami pod −50 nT nepřesáhne 24 hodin.","Zotavení je potvrzeno až po šesti po sobě jdoucích hodinách s Dst >= −30 nT; neúplný konec časové řady může zůstat bez potvrzení zotavení.","Historický katalog Dst sám o sobě neurčuje původ bouře; k atribuci CME/koronální díře je nutná samostatná analýza slunečního větru a IMF."]},"summary":{"events":len(events),"moderate_or_stronger":len(events),"strong":sum(e["category_x5"] in ("Silná","Superbouře") for e in events),"superstorms":sum(e["category_x5"]=="Superbouře" for e in events),"strongest_minimum_dst_nt":min((e["minimum_dst_nt"] for e in events),default=None)},"events":events,"collection_status":status}
    OUT.write_text(json.dumps(doc,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({"records":valid,"events":len(events),"summary":doc["summary"]},ensure_ascii=False))
if __name__=="__main__":main()
