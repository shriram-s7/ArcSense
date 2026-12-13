"""Method check: how accurately does ArcSense recover the radius of a curve
from an OSM-style polyline? Builds tangent-arc-tangent roads of KNOWN radius,
digitises them like a mapper would (uneven vertex spacing + position noise),
runs the detector, and reports the radius error.

This measures the algorithm only. Real-world accuracy must be checked
against measured curves (see radius_compare.py)."""
import json
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pipeline import config as C  # noqa: E402
from pipeline.geometry import resample, detect_curves  # noqa: E402


def make_road(R, defl_deg, rng, spacing=(8, 30), noise=1.0, tangent=400, adaptive=False):
    th = math.radians(defl_deg)
    L_arc = R * th
    # dense true centreline
    pts = []
    for s in np.arange(0, tangent, 1.0):
        pts.append((s, 0.0))
    for s in np.arange(0, L_arc, 0.5):
        a = s / R
        pts.append((tangent + R * math.sin(a), R * (1 - math.cos(a))))
    ex, ey = tangent + R * math.sin(th), R * (1 - math.cos(th))
    for s in np.arange(0, tangent, 1.0):
        pts.append((ex + s * math.cos(th), ey + s * math.sin(th)))
    P = np.array(pts)
    d = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(P, axis=0).T))])
    # mapper vertices: sparse on tangents, spacing range on the arc
    picks, s = [0.0], 0.0
    while s < d[-1]:
        on_arc = tangent - 30 < s < tangent + L_arc + 30
        if on_arc:
            step = rng.uniform(*spacing)
            if adaptive:  # mapper adds a vertex every 8-20 degrees of turn
                step = min(step, max(3.0, R * math.radians(rng.uniform(8, 20))))
        else:
            step = rng.uniform(80, 200)
        s += step
        picks.append(min(s, d[-1]))
    vx = np.interp(picks, d, P[:, 0]) + rng.normal(0, noise, len(picks))
    vy = np.interp(picks, d, P[:, 1]) + rng.normal(0, noise, len(picks))
    return vx, vy


def run(adaptive, rng):
    rows = []
    for R in [30, 50, 80, 120, 200, 350, 600]:
        for defl in [20, 45, 90, 150]:
            if R * math.radians(defl) < 15:
                continue
            for trial in range(10):
                x, y = make_road(R, defl, rng, adaptive=adaptive)
                g = resample(x, y, C.RESAMPLE_M)
                curves, _ = detect_curves(g["s"], g["x"], g["y"], g["heading"], C.RESAMPLE_M,
                                          g["vx"], g["vy"], g["vs"])
                if not curves:
                    rows.append(dict(R=R, defl=defl, found=False))
                    continue
                c = max(curves, key=lambda c: c["deflection_deg"])
                rows.append(dict(R=R, defl=defl, found=True, R_est=c["radius"],
                                 err_pct=100 * (c["radius"] - R) / R,
                                 conf=c["radius_confidence"], n_curves=len(curves)))
    found = [r for r in rows if r["found"]]
    err = np.array([abs(r["err_pct"]) for r in found])
    split = [r for r in found if r["n_curves"] > 1]
    summary = dict(
        cases=len(rows), detected=len(found),
        detection_rate_pct=round(100 * len(found) / len(rows), 1),
        median_abs_radius_error_pct=round(float(np.median(err)), 1),
        p90_abs_radius_error_pct=round(float(np.percentile(err, 90)), 1),
        cases_split_into_multiple_curves=len(split),
        settings=dict(position_noise_m=1.0,
                      heading_sigma_m=C.HEADING_SIGMA_M))
    by_R = {}
    for R in sorted({r["R"] for r in found}):
        e = [abs(r["err_pct"]) for r in found if r["R"] == R]
        by_R[R] = round(float(np.median(e)), 1)
    summary["median_abs_error_pct_by_radius"] = by_R
    for cf in ("high", "medium", "low"):
        e = [abs(r["err_pct"]) for r in found if r["conf"] == cf]
        if e:
            summary[f"{cf}_confidence"] = dict(
                n=len(e), median_abs_error_pct=round(float(np.median(e)), 1),
                p90_abs_error_pct=round(float(np.percentile(e, 90)), 1))
    low = [r for r in found if r["conf"] == "low"]
    if low:
        summary["low_confidence_overestimates_radius_pct"] = round(
            100 * sum(r["err_pct"] > 0 for r in low) / len(low), 1)
    summary["vertex_spacing"] = "adaptive (8-20 deg per vertex)" if adaptive else "uniform 8-30 m"
    return summary, rows


def main():
    out = {}
    for adaptive in (False, True):
        summary, rows = run(adaptive, np.random.default_rng(42))
        key = "adaptive_mapping" if adaptive else "uniform_mapping"
        out[key] = dict(summary=summary, cases=rows)
        print(key, json.dumps(summary, indent=2))
    (Path(__file__).parent / "synthetic_results.json").write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
