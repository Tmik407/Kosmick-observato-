#!/usr/bin/env python3
"""Generate next 48h Meteor-M passes over Litvinov using current TLE + SGP4."""
import json, math, urllib.request
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from sgp4.api import Satrec, jday

LAT, LON, ALT_KM = 50.604, 13.618, 0.30
SATELLITES = [(57166, "Meteor-M N2-3"), (59051, "Meteor-M N2-4")]
UTC = timezone.utc
LOCAL = ZoneInfo("Europe/Prague")

def fetch_tle(norad):
    url = f"https://celestrak.org/NORAD/elements/gp.php?CATNR={norad}&FORMAT=tle"
    with urllib.request.urlopen(url, timeout=20) as response:
        lines = response.read().decode().strip().splitlines()
    if len(lines) < 3:
        raise RuntimeError(f"Invalid TLE response for {norad}")
    return lines[0].strip(), lines[1].strip(), lines[2].strip()

def gmst(dt):
    jd, fr = jday(dt.year, dt.month, dt.day, dt.hour, dt.minute,
                  dt.second + dt.microsecond / 1e6)
    t = ((jd + fr) - 2451545.0) / 36525.0
    deg = 280.46061837 + 360.98564736629 * ((jd + fr) - 2451545.0) + 0.000387933*t*t - t*t*t/38710000.0
    return math.radians(deg % 360.0)

def elevation_azimuth(sat, dt):
    jd, fr = jday(dt.year, dt.month, dt.day, dt.hour, dt.minute,
                  dt.second + dt.microsecond / 1e6)
    error, pos, _ = sat.sgp4(jd, fr)
    if error:
        return None, None
    theta = gmst(dt)
    x, y, z = pos
    # TEME position to Earth-fixed approximation using GMST rotation.
    xe = x*math.cos(theta) + y*math.sin(theta)
    ye = -x*math.sin(theta) + y*math.cos(theta)
    lat, lon = math.radians(LAT), math.radians(LON)
    a, e2 = 6378.137, 6.69437999014e-3
    n = a / math.sqrt(1 - e2*math.sin(lat)**2)
    ox = (n + ALT_KM)*math.cos(lat)*math.cos(lon)
    oy = (n + ALT_KM)*math.cos(lat)*math.sin(lon)
    oz = (n*(1-e2) + ALT_KM)*math.sin(lat)
    dx, dy, dz = xe-ox, ye-oy, z-oz
    east = -math.sin(lon)*dx + math.cos(lon)*dy
    north = -math.sin(lat)*math.cos(lon)*dx - math.sin(lat)*math.sin(lon)*dy + math.cos(lat)*dz
    up = math.cos(lat)*math.cos(lon)*dx + math.cos(lat)*math.sin(lon)*dy + math.sin(lat)*dz
    elev = math.degrees(math.atan2(up, math.hypot(east, north)))
    az = math.degrees(math.atan2(east, north)) % 360
    return elev, az

def iso(dt):
    return dt.astimezone(LOCAL).isoformat(timespec="seconds")

def main():
    now = datetime.now(UTC).replace(microsecond=0)
    end = now + timedelta(hours=48)
    passes = []
    tle_meta = {}
    for norad, name in SATELLITES:
        title, l1, l2 = fetch_tle(norad)
        sat = Satrec.twoline2rv(l1, l2)
        tle_meta[str(norad)] = {"name": title, "line1": l1, "line2": l2}
        samples = []
        t = now
        while t <= end:
            el, az = elevation_azimuth(sat, t)
            samples.append((t, el if el is not None else -90.0, az or 0.0))
            t += timedelta(seconds=20)
        active = None
        for i, sample in enumerate(samples):
            if sample[1] >= 0 and active is None:
                active = i
            if active is not None and (sample[1] < 0 or i == len(samples)-1):
                stop = i if sample[1] < 0 else i
                segment = samples[active:stop+1]
                peak = max(segment, key=lambda x: x[1])
                if peak[1] >= 5:
                    passes.append({
                        "norad": norad, "satellite": name,
                        "aosUtc": segment[0][0].isoformat(),
                        "maxUtc": peak[0].isoformat(),
                        "losUtc": segment[-1][0].isoformat(),
                        "aosLocal": iso(segment[0][0]),
                        "maxLocal": iso(peak[0]),
                        "losLocal": iso(segment[-1][0]),
                        "maxElevationDeg": round(peak[1], 1),
                        "azimuthAtMaxDeg": round(peak[2], 1)
                    })
                active = None
    passes.sort(key=lambda p: p["aosUtc"])
    output = {
        "generatedUtc": now.isoformat(),
        "generatedLocal": iso(now),
        "location": {"name": "Litvínov", "latitude": LAT, "longitude": LON, "altitudeKm": ALT_KM},
        "prediction": "SGP4 from current CelesTrak GP TLE; elevation sampled every 20 seconds; passes shown when max elevation >= 5 degrees.",
        "tle": tle_meta,
        "passes": passes
    }
    with open("satellite-weather-x5/data/meteor-passes.json", "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)
        f.write("\\n")
    print(f"Generated {len(passes)} passes for Litvinov")

if __name__ == "__main__":
    main()
