"""Road geometry: chain OSM ways into continuous roads, resample them, and
detect horizontal curves with their radius and deflection angle."""
import math
from collections import defaultdict

import numpy as np
from scipy.ndimage import gaussian_filter1d

from . import config as C

R_EARTH = 6371008.8


class LocalProjection:
    """Equirectangular projection about the study-area centre (metres).
    Scale error is far below 0.1% over a district, negligible for radii."""

    def __init__(self, lat0, lon0):
        self.lat0, self.lon0 = lat0, lon0
        self.kx = math.radians(1) * R_EARTH * math.cos(math.radians(lat0))
        self.ky = math.radians(1) * R_EARTH

    def fwd(self, lat, lon):
        return (np.asarray(lon) - self.lon0) * self.kx, (np.asarray(lat) - self.lat0) * self.ky

    def inv(self, x, y):
        return np.asarray(y) / self.ky + self.lat0, np.asarray(x) / self.kx + self.lon0


# ---------------------------------------------------------------- chaining --
def _way_ok(tags):
    hw = tags.get("highway", "")
    if hw not in C.HIGHWAY_CLASSES:
        return False
    if tags.get("junction") in ("roundabout", "circular"):
        return False
    if tags.get("area") == "yes":
        return False
    return True


def _desired_speed(tags, oneway):
    ms = tags.get("maxspeed", "")
    try:
        v = float(ms.split()[0])
        if 20 <= v <= 130:
            return v, "osm_maxspeed"
    except (ValueError, IndexError):
        pass
    lanes = 0
    try:
        lanes = int(tags.get("lanes", "0").split(";")[0])
    except ValueError:
        pass
    divided = oneway and tags.get("highway") in ("motorway", "trunk", "primary") and lanes != 1
    return (C.DESIRED_SPEED_DIVIDED if divided else C.DESIRED_SPEED_OTHER), (
        "default_divided" if divided else "default_other")


def build_chains(ways):
    """ways: Overpass elements with 'nodes', 'geometry', 'tags'.
    Returns a list of chains. Each chain: dict(points=[(lat,lon)...],
    seg_tags=[tags per point-segment], oneway=bool).
    Two-way chains will later be analysed in both directions."""
    edges = []
    for w in ways:
        t = w.get("tags", {})
        if not _way_ok(t) or len(w.get("nodes", [])) < 2:
            continue
        nodes, geom = list(w["nodes"]), [(g["lat"], g["lon"]) for g in w["geometry"]]
        ow = t.get("oneway", "no")
        if t.get("highway") == "motorway" and ow == "no":
            ow = "yes"
        if ow == "-1":
            nodes, geom, ow = nodes[::-1], geom[::-1], "yes"
        edges.append(dict(nodes=nodes, geom=geom, tags=t, oneway=(ow == "yes")))

    chains = []
    for oneway in (True, False):
        E = [e for e in edges if e["oneway"] == oneway]
        if not E:
            continue
        ends = defaultdict(list)  # node -> [(edge idx, 'h'|'t')]
        for i, e in enumerate(E):
            ends[e["nodes"][0]].append((i, "h"))
            ends[e["nodes"][-1]].append((i, "t"))
        used = [False] * len(E)

        def nxt(node, cur):
            cand = [(i, end) for i, end in ends[node] if i != cur and not used[i]]
            if len(ends[node]) != 2 or len(cand) != 1:
                return None
            i, end = cand[0]
            if oneway and end != "h":
                return None
            return i, end

        for start in range(len(E)):
            if used[start]:
                continue
            used[start] = True
            seq = [(start, False)]  # (edge, reversed?)
            # extend forward
            node = E[start]["nodes"][-1]
            while True:
                r = nxt(node, seq[-1][0])
                if r is None:
                    break
                i, end = r
                used[i] = True
                rev = end == "t"
                seq.append((i, rev))
                node = E[i]["nodes"][0] if rev else E[i]["nodes"][-1]
            # extend backward
            node = E[start]["nodes"][0]
            while True:
                cand = [(i, end) for i, end in ends[node] if not used[i]]
                if len(ends[node]) != 2 or len(cand) != 1:
                    break
                i, end = cand[0]
                if oneway and end != "t":
                    break
                used[i] = True
                rev = end == "h"
                seq.insert(0, (i, rev))
                node = E[i]["nodes"][-1] if rev else E[i]["nodes"][0]

            pts, tags, nids = [], [], []
            for i, rev in seq:
                g = E[i]["geom"][::-1] if rev else E[i]["geom"]
                nd = E[i]["nodes"][::-1] if rev else E[i]["nodes"]
                if pts and pts[-1] == g[0]:
                    g, nd = g[1:], nd[1:]
                pts.extend(g)
                nids.extend(nd)
                tags.extend([E[i]["tags"]] * len(g))
            if len(pts) >= 3:
                chains.append(dict(points=pts, seg_tags=tags, oneway=oneway, node_ids=nids))
    # junction nodes: where three or more road branches meet
    nb = defaultdict(set)
    for e in edges:
        n = e["nodes"]
        for a, b in zip(n, n[1:]):
            nb[a].add(b)
            nb[b].add(a)
    junctions = {k for k, v in nb.items() if len(v) >= 3}
    for ch in chains:
        ch["junction_idx"] = [i for i, k in enumerate(ch["node_ids"]) if k in junctions]
    return chains


# ------------------------------------------------------------- resampling --
def resample(x, y, ds):
    d = np.hypot(np.diff(x), np.diff(y))
    keep = np.concatenate([[True], d > 0.01])
    x, y = x[keep], y[keep]
    d = np.hypot(np.diff(x), np.diff(y))
    s = np.concatenate([[0.0], np.cumsum(d)])
    n = max(int(s[-1] // ds), 1)
    si = np.linspace(0, s[-1], n + 1)
    seg = np.clip(np.searchsorted(s, si, side="right") - 1, 0, len(d) - 1)
    # heading of the original polyline segment each sample lies on
    hd = np.arctan2(np.diff(y), np.diff(x))
    return dict(s=si, x=np.interp(si, s, x), y=np.interp(si, s, y),
                heading=np.unwrap(hd[seg]), seg=seg, keep=keep,
                vx=x, vy=y, vs=s)


def curvature(heading, ds, sigma_m=C.HEADING_SIGMA_M):
    """Signed curvature (1/m) from smoothed heading. Smoothing turns the
    step-wise heading of an OSM polyline into a continuous turn rate."""
    h = gaussian_filter1d(heading, sigma_m / ds, mode="nearest")
    return np.gradient(h, ds), h


def fit_circle(x, y):
    """Algebraic (Kasa) least-squares circle fit, refined by Gauss-Newton.
    Returns radius (m) and RMS residual (m)."""
    xm, ym = x.mean(), y.mean()
    u, v = x - xm, y - ym
    A = np.column_stack([u, v, np.ones_like(u)])
    b = u ** 2 + v ** 2
    sol, *_ = np.linalg.lstsq(A, b, rcond=None)
    cx, cy = sol[0] / 2, sol[1] / 2
    r = math.sqrt(max(sol[2] + cx ** 2 + cy ** 2, 1e-9))
    for _ in range(20):  # geometric refinement
        dx, dy = u - cx, v - cy
        di = np.hypot(dx, dy) + 1e-12
        J = np.column_stack([-dx / di, -dy / di, -np.ones_like(di)])
        res = di - r
        step, *_ = np.linalg.lstsq(J, -res, rcond=None)
        cx, cy, r = cx + step[0], cy + step[1], r + step[2]
        if np.abs(step).max() < 1e-4:
            break
    res = np.hypot(u - cx, v - cy) - r
    return abs(r), float(np.sqrt(np.mean(res ** 2)))


def _fit_line(px, py):
    mx, my = px.mean(), py.mean()
    U, S, Vt = np.linalg.svd(np.column_stack([px - mx, py - my]), full_matrices=False)
    d = Vt[0]
    if np.dot(d, [px[-1] - px[0], py[-1] - py[0]]) < 0:
        d = -d
    return np.array([mx, my]), d


def _fillet_distance(P, pi, d1, d2, R, delta):
    """Distance of points P to a simple curve: tangent line 1 -> arc of radius R
    -> tangent line 2, with the lines meeting at pi."""
    T = R * math.tan(delta / 2)
    tp1, tp2 = pi - d1 * T, pi + d2 * T
    bis = d2 - d1
    bis = bis / (np.linalg.norm(bis) + 1e-12)
    centre = pi + bis * R / math.cos(delta / 2)
    q1, q2 = P - tp1, P - tp2
    t1 = q1 @ d1                       # > 0: past tangent point 1
    t2 = q2 @ d2                       # < 0: before tangent point 2
    l1 = np.abs(d1[0] * q1[:, 1] - d1[1] * q1[:, 0])
    l2 = np.abs(d2[0] * q2[:, 1] - d2[1] * q2[:, 0])
    arc = np.abs(np.hypot(P[:, 0] - centre[0], P[:, 1] - centre[1]) - R)
    on_arc = (t1 > 0) & (t2 < 0)
    out = np.where(t1 <= 0, l1, np.where(t2 >= 0, l2, arc))
    return out, on_arc


def fillet_fit(x, y, a, b, ds, vx, vy, vs, s):
    """Fit tangent-arc-tangent to a curve. a, b: resampled index range of the
    curve. Returns (radius, confidence, n_vertices_on_arc) or None."""
    tan_n = int(80 / ds)
    pad = int(C.HEADING_SIGMA_M / ds)
    i0, i1 = a - pad - tan_n, a - pad
    j0, j1 = b + pad, b + pad + tan_n
    if i1 - max(i0, 0) < int(25 / ds) or min(j1, len(x)) - j0 < int(25 / ds):
        return None
    i0, j1 = max(i0, 0), min(j1, len(x))
    p1, d1 = _fit_line(x[i0:i1], y[i0:i1])
    p2, d2 = _fit_line(x[j0:j1], y[j0:j1])
    cross = d1[0] * d2[1] - d1[1] * d2[0]
    if abs(cross) < 1e-6:
        return None
    delta = math.acos(np.clip(np.dot(d1, d2), -1, 1))
    if delta < math.radians(C.MIN_DEFLECTION_DEG) or delta > math.radians(175):
        return None
    t = ((p2[0] - p1[0]) * d2[1] - (p2[1] - p1[1]) * d2[0]) / cross
    pi = p1 + d1 * t
    m = (vs >= s[i1]) & (vs <= s[j0])
    P = np.column_stack([vx[m], vy[m]])
    if len(P) < 2:
        return None
    # largest radius that keeps the curve between the two tangent fits
    T_max = min(np.linalg.norm(pi - np.array([x[i1], y[i1]])),
                np.linalg.norm(pi - np.array([x[j0], y[j0]]))) + 60
    R_max = max(T_max / math.tan(delta / 2), 5.0)
    Rs = np.geomspace(5, min(R_max, 3000), 160)
    cost = [np.mean(_fillet_distance(P, pi, d1, d2, R, delta)[0] ** 2) for R in Rs]
    k = int(np.argmin(cost))
    lo, hi = Rs[max(k - 1, 0)], Rs[min(k + 1, len(Rs) - 1)]
    for _ in range(25):  # golden-section refine
        m1, m2 = lo + 0.382 * (hi - lo), lo + 0.618 * (hi - lo)
        c1 = np.mean(_fillet_distance(P, pi, d1, d2, m1, delta)[0] ** 2)
        c2 = np.mean(_fillet_distance(P, pi, d1, d2, m2, delta)[0] ** 2)
        lo, hi = (lo, m2) if c1 < c2 else (m1, hi)
    R = 0.5 * (lo + hi)
    d, on_arc = _fillet_distance(P, pi, d1, d2, R, delta)
    n_arc = int(on_arc.sum())
    rms = float(np.sqrt(np.mean(d ** 2)))
    if R < 8.0 or R > 0.98 * R_max:   # fit ran into a search limit: not measurable
        conf = "low"
    elif n_arc >= 3 and rms < 2.5:
        conf = "high"
    elif n_arc >= 2 and rms < 4:
        conf = "medium"
    else:                              # one kinked map point cannot define a radius
        conf = "low"
    return float(R), conf, n_arc, math.degrees(delta)


def _vertex_turns(vx, vy):
    hd = np.unwrap(np.arctan2(np.diff(vy), np.diff(vx)))
    seg_len = np.hypot(np.diff(vx), np.diff(vy))
    return np.diff(hd), seg_len  # turn at interior vertex i+1, segment lengths


def radius_from_vertices(vx, vy, vs, s0, s1, sign):
    """Estimate radius from the ORIGINAL map vertices of a curve.
    Returns (radius, confidence, n_vertices)."""
    m = (vs >= s0 - 5) & (vs <= s1 + 5)
    idx = np.where(m)[0]
    if len(idx) >= 4:
        r, rms = fit_circle(vx[idx], vy[idx])
        conf = "high" if (len(idx) >= 5 and rms < 2.0) else "medium"
        if r < 8.0:
            conf = "low"
        return r, conf, int(len(idx))
    # Too few vertices to fit a circle. Use the LARGEST radius the map allows:
    # spread the vertex turns over half of each neighbouring segment. This is
    # an upper bound on radius, so it never overstates the danger.
    turns, seg = _vertex_turns(vx, vy)
    win = (vs >= s0 - C.HEADING_SIGMA_M) & (vs <= s1 + C.HEADING_SIGMA_M)
    J = [v for v in np.where(win)[0] if 0 < v < len(vx) - 1
         and turns[v - 1] * sign > math.radians(1)]
    if not J:
        return None, "low", int(len(idx))
    tot = sum(turns[v - 1] * sign for v in J)
    length = (vs[J[-1]] - vs[J[0]]) + 0.5 * seg[J[0] - 1] + 0.5 * seg[J[-1]]
    return float(length / tot), "low", int(len(J))


def detect_curves(s, x, y, heading, ds, vx=None, vy=None, vs=None):
    """Find horizontal curves. Returns list of dicts with index range,
    radius, deflection, direction and a radius confidence flag.
    vx, vy, vs: original map vertices and their distance along the road."""
    k, hs = curvature(heading, ds)
    kth = 1.0 / C.CURVE_ENTER_RADIUS_M
    sign = np.sign(k) * (np.abs(k) > kth)
    regions, i, n = [], 0, len(k)
    while i < n:
        if sign[i] == 0:
            i += 1
            continue
        j = i
        while j + 1 < n and sign[j + 1] == sign[i]:
            j += 1
        regions.append([i, j, int(sign[i])])
        i = j + 1
    # merge same-direction regions separated by short gaps
    merged = []
    for r in regions:
        if merged and r[2] == merged[-1][2] and (r[0] - merged[-1][1]) * ds <= C.MERGE_GAP_M:
            merged[-1][1] = r[1]
        else:
            merged.append(r)

    if vx is None:
        vx, vy, vs = x, y, s
    pad = int(2 * C.HEADING_SIGMA_M / ds)
    curves = []
    for a, b, sg in merged:
        A, B = max(0, a - pad), min(len(k) - 1, b + pad)
        defl_deg = math.degrees(abs(hs[B] - hs[A]))
        if defl_deg < C.MIN_DEFLECTION_DEG or (b - a) < 2:
            continue
        seg = k[a:b + 1]
        peak = np.abs(seg).max()
        core = np.where(np.abs(seg) >= 0.5 * peak)[0] + a
        ca, cb = int(core.min()), int(core.max())
        ff = fillet_fit(x, y, a, b, ds, vx, vy, vs, s)
        if ff is not None:
            radius, conf, nv, defl_fit = ff
            method = "tangent-arc fit"
        else:  # reverse / compound curves without clean tangents
            radius, conf, nv = radius_from_vertices(vx, vy, vs, s[ca], s[cb], sg)
            method = "circle fit"
            if radius is None:
                continue
        # a circle cannot be sharper than the turn spread over the core allows
        if radius > C.MAX_REPORT_RADIUS_M:
            continue
        curves.append(dict(i0=a, i1=b, ic0=ca, ic1=cb, radius=float(radius),
                           deflection_deg=defl_deg, length_m=float((b - a) * ds),
                           direction="left" if sg > 0 else "right",
                           radius_confidence=conf, n_vertices=nv, radius_method=method))
    return curves, k
