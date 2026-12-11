"""Photo country from GPS EXIF — where was this photo taken?

Bang's request (2026-12-11): show the country of origin as a code
(ID, CN, ...) on the result. The only in-photo source is GPS EXIF,
so that is what this reads — never a signer-typed claim, same
principle as the AI label (detection, not declaration). No GPS in
the file means no country shown; the feature never guesses.

Reverse geocoding is fully offline: countries.json next to this
file holds simplified country outlines (234 countries, borders
simplified to ~2 km — plenty for a country code, useless for an
exact address, which is deliberate: downloads/results show the
code, not where somebody lives). Point-in-polygon with a
bounding-box prefilter.

Known limits: borders are simplified, so a photo taken right on a
border (or on a tiny islet, dropped from the dataset) can land on
the wrong side or in the sea, and GPS EXIF can be faked like any
other EXIF — this is a signal, not proof, same as everything
else here.
"""
from __future__ import annotations

import json
from pathlib import Path

_DATA = None  # {alpha2: {"name": str, "rings": [[[lon, lat], ...]]}}
_BOXES = None  # {alpha2: [(min_lon, min_lat, max_lon, max_lat, ring)]}


def _load() -> None:
    global _DATA, _BOXES
    if _DATA is not None:
        return
    path = Path(__file__).parent / "countries.json"
    _DATA = json.loads(path.read_text(encoding="utf-8"))
    _BOXES = {}
    for code, entry in _DATA.items():
        boxes = []
        for ring in entry["rings"]:
            lons = [p[0] for p in ring]
            lats = [p[1] for p in ring]
            boxes.append((min(lons), min(lats), max(lons), max(lats), ring))
        _BOXES[code] = boxes


def _dms_to_degrees(dms, ref) -> float | None:
    try:
        deg, minutes, seconds = (float(x) for x in dms)
    except (TypeError, ValueError):
        return None
    value = deg + minutes / 60.0 + seconds / 3600.0
    if str(ref).upper() in ("S", "W"):
        value = -value
    return value


def gps_from_exif(image_path) -> tuple[float, float] | None:
    """(lat, lon) from the photo's GPS EXIF, or None if absent."""
    try:
        from PIL import Image

        with Image.open(image_path) as img:
            gps = img.getexif().get_ifd(0x8825)  # GPS IFD
    except Exception:  # noqa: BLE001 - unreadable file: no location
        return None
    if not gps:
        return None
    # 1 = lat ref (N/S), 2 = lat DMS, 3 = lon ref (E/W), 4 = lon DMS
    lat = _dms_to_degrees(gps.get(2), gps.get(1, "N"))
    lon = _dms_to_degrees(gps.get(4), gps.get(3, "E"))
    if lat is None or lon is None:
        return None
    if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
        return None
    if lat == 0.0 and lon == 0.0:
        return None  # null island: a placeholder, not a place
    return lat, lon


def _point_in_ring(lon: float, lat: float, ring) -> bool:
    inside = False
    n = len(ring)
    j = n - 1
    for i in range(n):
        xi, yi = ring[i]
        xj, yj = ring[j]
        if (yi > lat) != (yj > lat):
            x_cross = (xj - xi) * (lat - yi) / (yj - yi) + xi
            if lon < x_cross:
                inside = not inside
        j = i
    return inside


def country_from_coords(lat: float, lon: float) -> dict | None:
    """{"code": "ID", "name": "Indonesia"} for a point, or None.

    None means ocean / not in the dataset — the honest answer for a
    photo taken at sea. When simplified outlines overlap (enclaves,
    border slop), the smallest containing ring wins, so e.g. Lesotho
    beats South Africa.
    """
    _load()
    best = None  # (ring_bbox_area, code)
    for code, boxes in _BOXES.items():
        for min_lon, min_lat, max_lon, max_lat, ring in boxes:
            if not (min_lon <= lon <= max_lon and min_lat <= lat <= max_lat):
                continue
            if _point_in_ring(lon, lat, ring):
                area = (max_lon - min_lon) * (max_lat - min_lat)
                if best is None or area < best[0]:
                    best = (area, code)
    if best is None:
        return None
    code = best[1]
    return {"code": code, "name": _DATA[code]["name"]}


def photo_country(image_path) -> dict | None:
    """Country where the photo was taken, from its GPS EXIF.

    Returns {"code", "name", "lat", "lon"} or None when the photo
    carries no GPS (most chat-shared photos) or the point is at sea.
    Callers that show results to other people should show the code
    and name only — lat/lon stays in the private view.
    """
    coords = gps_from_exif(image_path)
    if coords is None:
        return None
    lat, lon = coords
    country = country_from_coords(lat, lon)
    if country is None:
        return None
    return {**country, "lat": round(lat, 6), "lon": round(lon, 6)}
