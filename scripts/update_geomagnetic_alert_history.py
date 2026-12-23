#!/usr/bin/env python3
"""Archive NOAA geomagnetic alerts Kp 5-9 (G1-G5), preserving A and W products."""
import json, re, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

OUT = Path("data/space-weather/geomagnetic-alert-history.json")
URL = "https://services.swpc.noaa.gov/products/alerts.json"
PATTERN = re.compile(r"^K(0[5-9])([AW])$")

def parse_time(value):
    if not value:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%SZ"):
        try:
            return datetime.strptime(str(value), fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            pass
    return None

def main():
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(days=180)
    req = urllib.request.Request(URL, headers={
        "User-Agent": "Kosmicka-Observator-X5/1.0",
        "Cache-Control": "no-cache"
    })
    with urllib.request.urlopen(req, timeout=30) as response:
        payload = json.loads(response.read().decode("utf-8"))
    if not isinstance(payload, list) or not payload:
        raise RuntimeError("NOAA alerts endpoint returned no usable rows")
    headers = payload[0] if isinstance(payload[0], list) else None
    rows = ([dict(zip(headers, row)) for row in payload[1:] if isinstance(row, list)]
            if headers else [row for row in payload if isinstance(row, dict)])

    events = {}
    if OUT.exists():
        try:
            old = json.loads(OUT.read_text(encoding="utf-8"))
            for event in old.get("events", []):
                if not isinstance(event, dict):
                    continue
                issued = parse_time(event.get("issue_utc"))
                if issued and issued >= cutoff and event.get("product_id"):
                    events[event["product_id"] + "|" + event["issue_utc"]] = event
        except (OSError, ValueError, TypeError):
            pass

    expiry_re = re.compile(
        r"(?:Valid To|Now Valid Until):\s*(\d{4})\s+([A-Za-z]{3})\s+(\d{1,2})\s+(\d{4})",
        re.IGNORECASE
    )
    for row in rows:
        product = str(row.get("product_id") or "")
        match = PATTERN.match(product)
        if not match:
            continue
        issued = parse_time(row.get("issue_datetime"))
        if not issued or issued < cutoff:
            continue
        message = str(row.get("message") or "")
        valid = expiry_re.search(message)
        expiry = None
        if valid:
            try:
                expiry = datetime.strptime(
                    valid.group(1) + valid.group(2) + valid.group(3) + valid.group(4),
                    "%Y%b%d%H%M"
                ).replace(tzinfo=timezone.utc)
            except ValueError:
                pass
        event = {
            "product_id": product,
            "grade": "G" + str(int(match.group(1)) - 4),
            "kind": "confirmed" if match.group(2) == "A" else "watch",
            "issue_utc": issued.strftime("%Y-%m-%d %H:%M:%S"),
            "valid_to_utc": expiry.strftime("%Y-%m-%d %H:%M") if expiry else None,
            "message": message[:1600]
        }
        events[product + "|" + event["issue_utc"]] = event

    ordered = sorted(events.values(), key=lambda event: event["issue_utc"])[-1000:]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    result = {
        "source": "NOAA SWPC alerts.json",
        "updated_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "retention_days": 180,
        "events": ordered
    }
    tmp = OUT.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(result, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    tmp.replace(OUT)
    print(f"NOAA geomagnetic alert archive OK: {len(ordered)} events")
    if not ordered:
        print("No Kp 5-9 events currently available; empty archive is valid.")

if __name__ == "__main__":
    main()
