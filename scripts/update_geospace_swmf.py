#!/usr/bin/env python3
"""Download and compact the latest NOAA SWMF Geospace y0/z0 cuts."""
import datetime as dt, json, math, re, urllib.request, tempfile, os
import numpy as np
from html.parser import HTMLParser
from spacepy.pybats import IdlFile

BASE = "https://nomads.ncep.noaa.gov/pub/data/nccf/com/swmf/prod/"
OUT = "data/geospace-swmf-latest.json"
class Links(HTMLParser):
    def __init__(self): super().__init__(); self.href=[]
    def handle_starttag(self, tag, attrs):
        if tag == "a":
            h=dict(attrs).get("href")
            if h: self.href.append(h)
def get(url):
    req=urllib.request.Request(url,headers={"User-Agent":"KosmickaObservator-X5/1.0"})
    with urllib.request.urlopen(req,timeout=90) as r: return r.read()
def finite(a):
    return np.asarray(a,dtype=np.float64)
def main():
    p=Links(); p.feed(get(BASE).decode("utf-8","replace"))
    days=sorted({x.strip("/") for x in p.href if re.fullmatch(r"swmf\.\d{8}/?",x)})
    if not days: raise RuntimeError("NOAA NOMADS: no daily SWMF directory")
    day=days[-1]; root=BASE+day+"/GM/IO2/"
    q=Links(); q.feed(get(root).decode("utf-8","replace"))
    names=[x for x in q.href if x and not x.startswith("?")]
    result={"source":"NOAA SWMF Geospace (BATS-R-US MHD)","model_day":day,
            "generated_utc":dt.datetime.now(dt.timezone.utc).isoformat(),
            "format":"decimated physical model cut points","units":{"coordinates":"Earth radii (Re)","Rho":"protons/cm³","velocity":"km/s","P":"nPa","B":"nT"},"cuts":{}}
    with tempfile.TemporaryDirectory() as td:
        for prefix, coord2, plane in (("y0_","z","X–Z (rovníkový řez)"),("z0_","y","X–Y (poledníkový řez)")):
            matches=sorted(x for x in names if x.startswith(prefix))
            if not matches: raise RuntimeError("Missing "+prefix+" cut")
            name=matches[-1]; path=os.path.join(td,name)
            open(path,"wb").write(get(root+name))
            obj=IdlFile(path)
            x=finite(obj["x"]); c=finite(obj[coord2])
            rho=finite(obj["Rho"]); ux=finite(obj["Ux"]); uy=finite(obj["Uy"]); uz=finite(obj["Uz"])
            pressure=finite(obj["P"]); bx=finite(obj["Bx"]); by=finite(obj["By"]); bz=finite(obj["Bz"])
            n=len(x)
            if not all(len(a)==n for a in (c,rho,ux,uy,uz,pressure,bx,by,bz)): raise RuntimeError("Array length mismatch in "+name)
            speed=np.sqrt(ux*ux+uy*uy+uz*uz); bmag=np.sqrt(bx*bx+by*by+bz*bz)
            stride=max(1,math.ceil(n/7000)); ids=np.arange(0,n,stride)
            points=[]
            for i in ids:
                vals=[x[i],c[i],rho[i],speed[i],pressure[i],bmag[i]]
                if all(np.isfinite(v) for v in vals):
                    points.append([round(float(v),4) for v in vals])
            if len(points)<100: raise RuntimeError("Too few valid points in "+name)
            result["cuts"][prefix]={"file":name,"plane":plane,"grid":[int(v) for v in np.asarray(obj["grid"]).ravel()],
                "source_points":n,"display_points":len(points),"fields":["x_Re",coord2+"_Re","Rho","speed","P","Bmag"],"points":points}
    result["ok"]=True
    os.makedirs(os.path.dirname(OUT),exist_ok=True)
    with open(OUT,"w",encoding="utf-8") as f: json.dump(result,f,separators=(",",":"),ensure_ascii=False)
    print("Published payload:",result["model_day"],{k:v["display_points"] for k,v in result["cuts"].items()})
if __name__=="__main__": main()
