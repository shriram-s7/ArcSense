"""Compare ArcSense radii with radii measured by hand on satellite imagery.

How to measure (Google Earth / Google Maps satellite view):
  1. Open a curve from the ArcSense list ("Open in Google Maps").
  2. Pick three points on the road centreline: where the bend starts, the
     middle of the bend, and where it ends.
  3. Record their lat/lon in validation/measured_radii.csv:

     curve_id,lat1,lon1,lat2,lon2,lat3,lon3
     C00012,12.10231,78.15012,12.10301,78.15122,12.10290,78.15240

The radius of the circle through the three points is compared with
ArcSense's radius. Run:  python validation/radius_compare.py
Results are added to validation/field_results.json and shown in the app."""
import csv
import json
import math
from pathlib import Path

HERE = Path(__file__).parent
ROOT = HERE.parent


def circumradius(p1, p2, p3):
    lat0 = math.radians((p1[0] + p2[0] + p3[0]) / 3)
    k = 111195.0
    pts = [((lo) * k * math.cos(lat0), la * k) for la, lo in (p1, p2, p3)]
    (x1, y1), (x2, y2), (x3, y3) = pts
    a, b, c = math.dist(pts[1], pts[2]), math.dist(pts[0], pts[2]), math.dist(pts[0], pts[1])
    area2 = abs((x2 - x1) * (y3 - y1) - (x3 - x1) * (y2 - y1))
    return float("inf") if area2 == 0 else a * b * c / (2 * area2)


def main():
    curves = {c["id"]: c for c in json.loads((ROOT / "web/data/curves.json").read_text())}
    rows = list(csv.DictReader(open(HERE / "measured_radii.csv")))
    out = []
    for r in rows:
        c = curves.get(r["curve_id"])
        if not c:
            print("unknown curve", r["curve_id"])
            continue
        p = [(float(r[f"lat{i}"]), float(r[f"lon{i}"])) for i in (1, 2, 3)]
        meas = circumradius(*p)
        out.append(dict(id=c["id"], road=c["road"], measured=meas, arcsense=c["radius_m"],
                        conf=c["radius_confidence"], err_pct=100 * (c["radius_m"] - meas) / meas))
    for o in out:
        print(f"{o['id']} {o['road'][:28]:28s} measured {o['measured']:7.1f} m  ArcSense {o['arcsense']:7.1f} m  "
              f"({o['err_pct']:+.0f}%, {o['conf']})")
    if not out:
        return
    errs = sorted(abs(o["err_pct"]) for o in out)
    med = errs[len(errs) // 2]
    within20 = 100 * sum(e <= 20 for e in errs) / len(errs)
    text = (f"{len(out)} curves measured on satellite imagery: median radius error {med:.0f}%, "
            f"{within20:.0f}% within ±20%.")
    print(text)
    f = HERE / "field_results.json"
    data = json.loads(f.read_text()) if f.exists() else {"rows": []}
    data["rows"] = [r for r in data["rows"] if not r[0].startswith("Radius vs satellite")]
    data["rows"].append(["Radius vs satellite measurement", text])
    f.write_text(json.dumps(data, indent=1))


if __name__ == "__main__":
    main()
