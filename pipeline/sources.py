"""Data sources: OpenStreetMap roads (Overpass API) and terrain elevation
(AWS Terrain Tiles, Terrarium encoding). Raw downloads are cached in data_raw/."""
import io
import json
import math
import time
from pathlib import Path

import numpy as np
import requests
from PIL import Image

from . import config as C

import os
RAW = Path(os.environ.get("ARCSENSE_RAW", Path(__file__).resolve().parents[1] / "data_raw"))
RAW.mkdir(parents=True, exist_ok=True)
# Public Overpass instances, tried in order (override with ARCSENSE_OVERPASS)
OVERPASS_ENDPOINTS = [os.environ["ARCSENSE_OVERPASS"]] if os.environ.get("ARCSENSE_OVERPASS") else [
    "https://overpass-api.de/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
]
UA = {"User-Agent": "ArcSense/1.0 (road-safety research prototype)"}


def _overpass(query, cache_name):
    f = RAW / cache_name
    if f.exists():
        return json.loads(f.read_text())
    last = None
    for url in OVERPASS_ENDPOINTS:
        for attempt in range(2):
            try:
                r = requests.post(url, data={"data": query}, headers=UA, timeout=300)
                if r.status_code == 200 and r.text.lstrip().startswith("{") and '"elements"' in r.text:
                    f.write_text(r.text)
                    return r.json()
                last = f"{url}: HTTP {r.status_code} {r.text[:120]!r}"
            except requests.RequestException as ex:
                last = f"{url}: {ex}"
            time.sleep(5 * (attempt + 1))
        print("  Overpass endpoint failed:", last)
    raise RuntimeError("All Overpass endpoints failed. Last error: " + str(last))


def fetch_district():
    """District boundary (admin_level 5 in India) and screened highways."""
    name = C.DISTRICT_NAME
    area = (f'area["boundary"="administrative"]["admin_level"="5"]'
            f'["name"~"^{name}( District)?$",i]->.d;')
    hw = "|".join(C.HIGHWAY_CLASSES)
    q_roads = f'[out:json][timeout:240];{area}way(area.d)["highway"~"^({hw})$"];out body geom;'
    q_bound = f'[out:json][timeout:120];{area}rel(pivot.d);out geom;'
    roads = _overpass(q_roads, f"roads_{name}.json")
    ways = [e for e in roads.get("elements", []) if e["type"] == "way"]
    boundary = None
    if ways:
        try:
            boundary = _overpass(q_bound, f"boundary_{name}.json")
        except Exception:
            boundary = None
    else:  # fall back to bounding box
        s, w, n, e = C.FALLBACK_BBOX
        q = f'[out:json][timeout:240];way({s},{w},{n},{e})["highway"~"^({hw})$"];out body geom;'
        roads = _overpass(q, f"roads_{name}_bbox.json")
        ways = [e for e in roads.get("elements", []) if e["type"] == "way"]
    return ways, boundary, roads.get("osm3s", {}).get("timestamp_osm_base")


def boundary_rings(boundary):
    """Outer rings of the district boundary relation as [[lon,lat],...] lists."""
    if not boundary:
        return []
    rings = []
    for el in boundary.get("elements", []):
        for m in el.get("members", []):
            if m.get("type") == "way" and m.get("role") in ("outer", "") and "geometry" in m:
                rings.append([[p["lon"], p["lat"]] for p in m["geometry"]])
    return rings


# ------------------------------------------------------------------- DEM --
TILE = "https://elevation-tiles-prod.s3.amazonaws.com/terrarium/{z}/{x}/{y}.png"
Z = 12


def _tile_xy(lat, lon, z):
    n = 2 ** z
    x = (lon + 180) / 360 * n
    y = (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n
    return x, y


class DEM:
    """Elevation mosaic for a bounding box with bilinear sampling and a
    terrain-slope raster (m/m)."""

    def __init__(self, south, west, north, east, z=Z):
        self.z = z
        x0, y1 = _tile_xy(south, west, z)
        x1, y0 = _tile_xy(north, east, z)
        self.tx0, self.ty0 = int(x0), int(y0)
        tx1, ty1 = int(x1), int(y1)
        nx, ny = tx1 - self.tx0 + 1, ty1 - self.ty0 + 1
        H = np.zeros((ny * 256, nx * 256), np.float32)
        cache = RAW / "dem"
        cache.mkdir(exist_ok=True)
        for ty in range(self.ty0, ty1 + 1):
            for tx in range(self.tx0, tx1 + 1):
                f = cache / f"{z}_{tx}_{ty}.png"
                if not f.exists():
                    r = requests.get(TILE.format(z=z, x=tx, y=ty), headers=UA, timeout=60)
                    r.raise_for_status()
                    f.write_bytes(r.content)
                a = np.asarray(Image.open(f).convert("RGB"), np.float32)
                h = a[..., 0] * 256 + a[..., 1] + a[..., 2] / 256 - 32768
                oy, ox = (ty - self.ty0) * 256, (tx - self.tx0) * 256
                H[oy:oy + 256, ox:ox + 256] = h
        self.H = H
        lat_c = (south + north) / 2
        self.px_m = 40075016.686 * math.cos(math.radians(lat_c)) / (256 * 2 ** z)
        gy, gx = np.gradient(H, self.px_m)
        from scipy.ndimage import uniform_filter
        # terrain slope averaged over ~150 m, to classify terrain (IRC)
        self.slope = uniform_filter(np.hypot(gx, gy), size=max(3, int(150 / self.px_m)))

    def _pix(self, lat, lon):
        x, y = _tile_xy_vec(np.asarray(lat), np.asarray(lon), self.z)
        return (x - self.tx0) * 256 - 0.5, (y - self.ty0) * 256 - 0.5

    def _bilinear(self, A, lat, lon):
        px, py = self._pix(lat, lon)
        px = np.clip(px, 0, A.shape[1] - 1.001)
        py = np.clip(py, 0, A.shape[0] - 1.001)
        x0, y0 = np.floor(px).astype(int), np.floor(py).astype(int)
        fx, fy = px - x0, py - y0
        return (A[y0, x0] * (1 - fx) * (1 - fy) + A[y0, x0 + 1] * fx * (1 - fy)
                + A[y0 + 1, x0] * (1 - fx) * fy + A[y0 + 1, x0 + 1] * fx * fy)

    def elevation(self, lat, lon):
        return self._bilinear(self.H, lat, lon)

    def terrain_slope(self, lat, lon):
        return self._bilinear(self.slope, lat, lon)


def _tile_xy_vec(lat, lon, z):
    n = 2 ** z
    x = (lon + 180) / 360 * n
    y = (1 - np.arcsinh(np.tan(np.radians(lat))) / np.pi) / 2 * n
    return x, y
