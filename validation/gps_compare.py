"""Compare a real GPS ride/drive log with ArcSense's arrival-speed model.

Record a trip with any phone GPS logger that exports GPX (one point per
second is ideal). Ride/drive normally and legally - do NOT test curves at
speed. Save the file as validation/ride.gpx and run:
    python validation/gps_compare.py validation/ride.gpx

For every ArcSense curve the track passes through, it reports the speed you
actually carried 100 m before the curve and inside it, next to the model.
Note: a two-wheeler at legal speed is not the same driver the model assumes
(a car at the limit); report the comparison with that caveat."""
import json
import math
import sys
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).parent
ROOT = HERE.parent
K = 111195.0


def load_gpx(path):
    ns = {"g": "http://www.topografix.com/GPX/1/1"}
    root = ET.parse(path).getroot()
    pts = []
    for t in root.iter():
        if t.tag.endswith("trkpt"):
            tm = next((c.text for c in t if c.tag.endswith("time")), None)
            if tm:
                pts.append((float(t.get("lat")), float(t.get("lon")),
                            datetime.fromisoformat(tm.replace("Z", "+00:00")).timestamp()))
    return pts


def main(path):
    pts = load_gpx(path)
    lat0 = math.radians(pts[0][0])
    xy = [(lo * K * math.cos(lat0), la * K, t) for la, lo, t in pts]
    sp = [0.0]
    for a, b in zip(xy, xy[1:]):
        dt = max(b[2] - a[2], 0.5)
        sp.append(math.dist(a[:2], b[:2]) / dt * 3.6)
    curves = json.loads((ROOT / "web/data/curves.json").read_text())
    res = []
    for c in curves:
        if c["v_safe"] is None:
            continue
        cx, cy = c["center"][0] * K * math.cos(lat0), c["center"][1] * K
        d = [math.hypot(x - cx, y - cy) for x, y, _ in xy]
        i = min(range(len(d)), key=d.__getitem__)
        if d[i] > 25:
            continue
        # walk back 100 m from the curve centre
        j, acc = i, 0.0
        while j > 0 and acc < 100 + c["length_m"] / 2:
            acc += math.dist(xy[j][:2], xy[j - 1][:2])
            j -= 1
        in_curve = min(sp[max(0, i - 2):i + 3])
        res.append(dict(id=c["id"], road=c["road"], observed_before=sp[j], observed_in=in_curve,
                        v_safe=c["v_safe"], model_arrival=max(
                            (d_["scenarios"]["0"]["v_approach"] for d_ in c["directions"].values()), default=None)))
    for r in res:
        print(f"{r['id']} {r['road'][:26]:26s} you: {r['observed_before']:5.1f} before, {r['observed_in']:5.1f} in curve | "
              f"model arrival {r['model_arrival']:5.1f}, safe {r['v_safe']:5.1f} km/h")
    if res:
        slowed = sum(r["observed_in"] < r["observed_before"] - 5 for r in res)
        text = (f"GPS ride through {len(res)} screened curves: rider slowed by more than 5 km/h at {slowed}; "
                f"rider speed in curve vs ArcSense safe speed compared curve by curve (two-wheeler, legal speed).")
        print(text)
        f = HERE / "field_results.json"
        data = json.loads(f.read_text()) if f.exists() else {"rows": []}
        data["rows"] = [r for r in data["rows"] if not r[0].startswith("GPS ride")]
        data["rows"].append(["GPS ride check", text])
        f.write_text(json.dumps(data, indent=1))
        (HERE / "gps_compare_results.json").write_text(json.dumps(res, indent=1))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else HERE / "ride.gpx")
