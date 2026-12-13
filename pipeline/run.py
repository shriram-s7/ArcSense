"""ArcSense pipeline: OSM roads + terrain -> curve risk data for the web app.

Usage:  python -m pipeline.run            (from the repository root)
Output: web/data/*.json"""
import json
import math
import time
from pathlib import Path

import numpy as np
from scipy.ndimage import gaussian_filter1d

from . import config as C
from .geometry import LocalProjection, build_chains, resample, detect_curves, _desired_speed
from .sources import fetch_district, boundary_rings, DEM
from .speed import design_speed, lamm_class, simulate, braking_distance, advisory, FIXES

ROOT = Path(__file__).resolve().parents[1]
import os
OUT = Path(os.environ.get("ARCSENSE_OUT", ROOT / "web" / "data"))
DS = C.RESAMPLE_M
COMPASS = ["northbound", "north-eastbound", "eastbound", "south-eastbound",
           "southbound", "south-westbound", "westbound", "north-westbound"]


def compass(dx, dy):
    ang = (math.degrees(math.atan2(dx, dy)) + 360) % 360
    return COMPASS[int((ang + 22.5) // 45) % 8]


def r1(v):
    return None if v is None else round(float(v), 1)


def road_label(tags):
    ref, name = tags.get("ref", ""), tags.get("name", "")
    if ref and name:
        return f"{ref} · {name}"
    return ref or name or tags.get("highway", "road").title()


def analyse_direction(dirn, n, desired, grade, curves_dir, scen_store):
    """curves_dir: list of dicts (i0, i1, v_safe, key). Fills scen_store[key][dirn]."""
    out = {}
    for over in C.OVERSPEED_SCENARIOS:
        v, appr = simulate(DS, desired, curves_dir, over)
        out[over] = (v, appr)
    for k, c in enumerate(curves_dir):
        if c["v_safe"] is None:
            continue
        i0, i1 = c["i0"], c["i1"]
        b0 = max(0, i0 - int(150 / DS))
        g = float(np.mean(grade[b0:i0 + 1])) if i0 > b0 else 0.0
        scen = {}
        for over in C.OVERSPEED_SCENARIOS:
            va = out[over][1][k]
            gap = va - c["v_safe"]
            scen[str(over)] = dict(v_approach=r1(va), gap=r1(gap), cls=lamm_class(gap),
                                   brake_m=r1(braking_distance(va, c["v_safe"], g)))
        # speed chart data (scenario 0), every 20 m
        p0 = max(0, i0 - int(C.PROFILE_BEFORE_M / DS))
        p1 = min(n - 1, i1 + int(C.PROFILE_AFTER_M / DS))
        idx = np.arange(p0, p1 + 1, int(20 / DS))
        prof = dict(s=[round(float((i - i0) * DS)) for i in idx],
                    carried={str(o): [r1(out[o][0][i]) for i in idx] for o in C.OVERSPEED_SCENARIOS},
                    desired=[r1(desired[i]) for i in idx],
                    curve=[0, round((i1 - i0) * DS)])
        scen_store[c["key"]][dirn] = dict(scenarios=scen, grade_pct=r1(100 * g),
                                          v_desired=r1(desired[i0]), profile=prof)
    return out


def main():
    t0 = time.time()
    OUT.mkdir(parents=True, exist_ok=True)
    print("Fetching OSM roads ...")
    ways, boundary, osm_ts = fetch_district()
    print(f"  {len(ways)} ways")
    lats = [g["lat"] for w in ways for g in w["geometry"]]
    lons = [g["lon"] for w in ways for g in w["geometry"]]
    S, N, W, E = min(lats), max(lats), min(lons), max(lons)
    proj = LocalProjection((S + N) / 2, (W + E) / 2)

    dem = None
    try:
        print("Fetching terrain ...")
        dem = DEM(S - 0.01, W - 0.01, N + 0.01, E + 0.01)
    except Exception as ex:  # keep going without terrain
        print("  terrain unavailable:", ex)

    chains = build_chains(ways)
    print(f"  {len(chains)} road chains")
    curves_out, roads_out, drives = [], [], []
    scen_store = {}
    total_m = 0.0
    cid = 0
    for ci, ch in enumerate(chains):
        la = np.array([p[0] for p in ch["points"]])
        lo = np.array([p[1] for p in ch["points"]])
        x, y = proj.fwd(la, lo)
        g = resample(x, y, DS)
        n = len(g["s"])
        if n < 10:
            continue
        L = float(g["s"][-1])
        total_m += L * (1 if ch["oneway"] else 1)
        tags_k = [t for t, k in zip(ch["seg_tags"], g["keep"]) if k]
        seg_tags = [tags_k[min(j, len(tags_k) - 1)] for j in g["seg"]]
        desired = np.array([_desired_speed(t, ch["oneway"])[0] for t in seg_tags])
        plat, plon = proj.inv(g["x"], g["y"])
        if dem is not None:
            elev = gaussian_filter1d(dem.elevation(plat, plon), 100 / DS, mode="nearest")
            grade = np.clip(np.gradient(elev, DS), -0.12, 0.12)
        else:
            elev, grade = np.zeros(n), np.zeros(n)

        # network geometry for the map (every ~25 m)
        step = max(1, int(25 / DS))
        roads_out.append(dict(
            road=road_label(seg_tags[0]), cls=seg_tags[0].get("highway"),
            oneway=ch["oneway"],
            path=[[round(float(plon[i]), 5), round(float(plat[i]), 5)] for i in range(0, n, step)]
            + [[round(float(plon[-1]), 5), round(float(plat[-1]), 5)]]))

        found, _ = detect_curves(g["s"], g["x"], g["y"], g["heading"], DS, g["vx"], g["vy"], g["vs"])
        # distance along the road of junction nodes (vertex index -> kept vertex -> s)
        kept_idx = np.cumsum(g["keep"]) - 1
        junc_s = np.array([g["vs"][kept_idx[i]] for i in ch.get("junction_idx", []) if i < len(kept_idx)])
        curves_fwd = []
        for c in found:
            mid = (c["ic0"] + c["ic1"]) // 2
            slope = float(dem.terrain_slope(plat[mid], plon[mid])) if dem is not None else 0.0
            hill = slope > C.HILL_TERRAIN_SLOPE
            s0c, s1c = g["s"][c["i0"]] - 30, g["s"][c["i1"]] + 30
            at_junction = bool(len(junc_s) and np.any((junc_s >= s0c) & (junc_s <= s1c)))
            if at_junction:
                c["radius_confidence"] = "low"
            ok = c["radius_confidence"] != "low"
            v_safe = design_speed(c["radius"], hill) if ok else None
            key = f"C{cid:05d}"
            cid += 1
            tags = seg_tags[mid]
            pidx = list(range(c["i0"], c["i1"] + 1, 2)) or [c["i0"]]
            rec = dict(
                id=key, road=road_label(tags), cls=tags.get("highway"),
                divided=ch["oneway"],
                center=[round(float(plon[mid]), 5), round(float(plat[mid]), 5)],
                path=[[round(float(plon[i]), 5), round(float(plat[i]), 5)] for i in pidx],
                radius_m=r1(c["radius"]), radius_confidence=c["radius_confidence"],
                radius_method=c["radius_method"], map_vertices=c["n_vertices"], at_junction=at_junction,
                deflection_deg=r1(c["deflection_deg"]), length_m=r1(c["length_m"]),
                terrain="hill" if hill else "plain/rolling", terrain_slope_pct=r1(100 * slope),
                superelevation=C.E_MAX_HILL if hill else C.E_MAX_PLAIN,
                v_safe=r1(v_safe), elevation_m=r1(elev[mid]) if dem is not None else None,
                directions={})
            curves_out.append(rec)
            scen_store[key] = {}
            curves_fwd.append(dict(i0=c["i0"], i1=c["i1"], v_safe=v_safe, key=key))

        # direction labels from overall travel direction of the chain
        dx, dy = g["x"][-1] - g["x"][0], g["y"][-1] - g["y"][0]
        dirs = [("fwd", compass(dx, dy))]
        if not ch["oneway"]:
            dirs.append(("rev", compass(-dx, -dy)))
        for dname, label in dirs:
            if dname == "fwd":
                d_desired, d_grade, cd = desired, grade, curves_fwd
                d_lat, d_lon = plat, plon
            else:
                d_desired, d_grade = desired[::-1], -grade[::-1]
                cd = [dict(i0=n - 1 - c["i1"], i1=n - 1 - c["i0"], v_safe=c["v_safe"], key=c["key"])
                      for c in curves_fwd][::-1]
                d_lat, d_lon = plat[::-1], plon[::-1]
            res = analyse_direction(label, n, d_desired, d_grade, cd, scen_store)
            # drive-through candidate
            poor = [c for c in cd if c["v_safe"] is not None
                    and scen_store[c["key"]].get(label, {}).get("scenarios", {}).get("0", {}).get("cls") in ("poor", "fair")]
            if poor and L > 5000:
                st = int(20 / DS)
                v0 = res[0][0]
                pts = [[round(float(d_lon[i]), 5), round(float(d_lat[i]), 5), r1(v0[i]), r1(d_desired[i])]
                       for i in range(0, n, st)]
                events = [dict(id=c["key"], at=c["i0"] // st, end=c["i1"] // st) for c in cd if c["v_safe"] is not None]
                drives.append(dict(road=road_label(seg_tags[n // 2]), direction=label,
                                   trunk=seg_tags[n // 2].get("highway") in ("trunk", "motorway"),
                                   length_km=round(L / 1000, 1), poor=len(poor),
                                   points=pts, events=events))

    for rec in curves_out:
        rec["directions"] = scen_store[rec["id"]]
        worst = None
        for over in map(str, C.OVERSPEED_SCENARIOS):
            gaps = [d["scenarios"][over]["gap"] for d in rec["directions"].values()]
            rec[f"gap_{over}"] = max(gaps) if gaps else None
            rec[f"cls_{over}"] = lamm_class(max(gaps)) if gaps else "unknown"
        best_dir = max(rec["directions"].items(), key=lambda kv: kv[1]["scenarios"]["0"]["gap"],
                       default=(None, None))
        rec["worst_direction"] = best_dir[0]
        vd = best_dir[1]["v_desired"] if best_dir[1] else None
        rec["advisory_kmh"] = advisory(rec["v_safe"], vd) if (rec["v_safe"] and vd) else None
        rec["fixes"] = FIXES.get(rec["cls_0"], [
            "At a road junction: turning movement, not a through-curve; assess as a junction" if rec["at_junction"]
            else "Map too coarse to measure radius: field check needed"])

    # rank: poor first by gap, then fair ...
    curves_out.sort(key=lambda r: -(r["gap_0"] if r["gap_0"] is not None else -999))
    for i, r in enumerate(curves_out):
        r["rank"] = i + 1

    drives.sort(key=lambda d: (not d["trunk"], -d["poor"]))
    drives = drives[:8]

    def count(cls_key):
        from collections import Counter
        return dict(Counter(r[cls_key] for r in curves_out))

    vfile = ROOT / "validation" / "synthetic_results.json"
    validation = dict(rows=[])
    if vfile.exists():
        vs = json.loads(vfile.read_text())
        for key, label in (("uniform_mapping", "sparse, evenly spaced map points"),
                           ("adaptive_mapping", "map points added on bends")):
            s_ = vs[key]["summary"]
            h = s_.get("high_confidence", {})
            validation["rows"].append([
                f"Radius accuracy, synthetic test ({label})",
                f"{s_['cases']} curves of known radius 30-600 m, 1 m map noise: high-confidence radii median error "
                f"{h.get('median_abs_error_pct')}%, 90th percentile {h.get('p90_abs_error_pct')}% "
                f"({h.get('n')} of {s_['cases']} curves rated high confidence)."])
    ffile = ROOT / "validation" / "field_results.json"
    if ffile.exists():
        validation["rows"] += json.loads(ffile.read_text()).get("rows", [])
    else:
        validation["rows"].append(["Field validation", "Pending: satellite-measured radii and GPS ride speeds (see validation/)."])

    summary = dict(
        validation=validation,
        district=C.DISTRICT_NAME, generated=time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime()),
        osm_data_timestamp=osm_ts, carriageway_km=round(total_m / 1000, 1),
        road_chains=len(roads_out), curves=len(curves_out),
        by_class={str(o): count(f"cls_{o}") for o in C.OVERSPEED_SCENARIOS},
        by_confidence={k: sum(r["radius_confidence"] == k for r in curves_out) for k in ("high", "medium", "low")},
        at_junction=sum(r["at_junction"] for r in curves_out),
        terrain_available=dem is not None, bbox=[W, S, E, N],
        boundary=boundary_rings(boundary),
        assumptions=dict(
            design_speed="V = sqrt(127 R (e+f)), f = %.2f, e = %.2f plain/rolling, %.2f hill (IRC)" % (
                C.FRICTION_F, C.E_MAX_PLAIN, C.E_MAX_HILL),
            hill_terrain="terrain slope > %d%% (IRC terrain classification)" % (100 * C.HILL_TERRAIN_SLOPE),
            driver_speed="car limits of MoRTH S.O. 1522(E) 2018: %d km/h divided 4-lane, %d km/h other roads; OSM maxspeed where tagged" % (
                C.DESIRED_SPEED_DIVIDED, C.DESIRED_SPEED_OTHER),
            acceleration="%.2f m/s^2 (FHWA-RD-99-171 speed-profile model)" % C.ACCEL_MS2,
            braking="%.1f m/s^2 adjusted for grade (AASHTO design deceleration)" % C.BRAKE_DECEL_MS2,
            grading="Lamm Criterion I: gap <= %d good, <= %d fair, > %d poor (km/h)" % (
                C.LAMM_GOOD, C.LAMM_FAIR, C.LAMM_FAIR)),
        runtime_s=round(time.time() - t0, 1))

    (OUT / "curves.json").write_text(json.dumps(curves_out, separators=(",", ":")))
    (OUT / "roads.json").write_text(json.dumps(roads_out, separators=(",", ":")))
    (OUT / "drives.json").write_text(json.dumps(drives, separators=(",", ":")))
    (OUT / "summary.json").write_text(json.dumps(summary, indent=1))
    print(json.dumps({k: v for k, v in summary.items() if k not in ("boundary", "assumptions")}, indent=1))


if __name__ == "__main__":
    main()
