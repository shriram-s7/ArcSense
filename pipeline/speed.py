"""Speed model: curve design speed (IRC), driver approach speed (speed-profile
simulation), Lamm design-consistency grading, braking need and fixes."""
import math

import numpy as np

from . import config as C


def design_speed(radius_m, hill):
    """Safe (design) speed of a curve, km/h: V = sqrt(127 R (e + f))."""
    e = C.E_MAX_HILL if hill else C.E_MAX_PLAIN
    return min(math.sqrt(127.0 * radius_m * (e + C.FRICTION_F)), C.MAX_SAFE_SPEED)


def lamm_class(gap):
    if gap <= C.LAMM_GOOD:
        return "good"
    if gap <= C.LAMM_FAIR:
        return "fair"
    return "poor"


FIXES = {
    "good": ["No speed-related action needed; keep markings maintained"],
    "fair": ["Curve warning sign with advisory speed plaque",
             "Refresh edge and centre lines; add raised pavement markers (cat's eyes)",
             "Delineator posts on the outside of the curve for night visibility"],
    "poor": ["Chevron alignment signs through the curve",
             "Curve warning sign with advisory speed plaque on the approach",
             "Transverse bar markings / rumble strips on the approach",
             "Delineators and raised pavement markers for night visibility",
             "Refer for engineering review: superelevation and crash barrier"],
}


def simulate(ds, desired, curves, overspeed=0.0):
    """Forward speed-profile pass for one direction of travel.
    desired: km/h per sample. curves: list with i0, i1, v_safe (None = unknown).
    Returns carried speed (km/h, never slowing for the NEXT curve until on it)
    and the approach speed at each curve's start."""
    n = len(desired)
    a = C.ACCEL_MS2
    cap = np.full(n, np.inf)
    starts = {}
    for k, c in enumerate(curves):
        if c["v_safe"] is not None:
            cap[c["i0"]:c["i1"] + 1] = np.minimum(cap[c["i0"]:c["i1"] + 1], c["v_safe"])
        starts.setdefault(c["i0"], []).append(k)
    v = np.empty(n)
    approach = [None] * len(curves)
    prev = (desired[0] + overspeed) / 3.6
    for i in range(n):
        vfree = min((desired[i] + overspeed) / 3.6, math.sqrt(prev ** 2 + 2 * a * ds))
        for k in starts.get(i, []):
            approach[k] = vfree * 3.6
        prev = min(vfree, cap[i] / 3.6)
        v[i] = prev * 3.6
    return v, approach


def braking_distance(v_from, v_to, grade):
    """Distance (m) to slow from v_from to v_to (km/h) at the AASHTO design
    deceleration, on a grade (+ uphill, - downhill)."""
    if v_from <= v_to:
        return 0.0
    a_eff = C.BRAKE_DECEL_MS2 + C.G * grade
    a_eff = max(a_eff, 1.0)
    return ((v_from / 3.6) ** 2 - (v_to / 3.6) ** 2) / (2 * a_eff)


def advisory(v_safe, v_desired):
    if v_safe >= v_desired:
        return None
    return int(max(20, 5 * math.floor(v_safe / 5)))
