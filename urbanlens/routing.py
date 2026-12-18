"""Unified road-network routing and isochrone accessibility via Valhalla + OSRM.

Uses Valhalla's ``/route`` and ``/isochrone`` endpoints (``URBANLENS_VALHALLA``,
defaulting to the FOSSGIS public instance) with automatic fallback to the OSRM
public router (``URBANLENS_OSRM``, defaulting to ``https://router.project-osrm.org``)
whenever Valhalla fails or rate-limits. Persistent SQLite caching in ``route_cache``
keeps repeated requests instant and offline-resilient.

Strict fallback rule:
Only if BOTH Valhalla and OSRM are unreachable, time out, or return invalid
responses does this module fall back to a clearly labelled
``"straight_line_approximation"`` with ``routing_source="straight_line_fallback"``
and ``confidence_reduced=True``. Straight-line distance is NEVER presented as road
travel time (``travel_time_min`` and ``road_distance_m`` are ``None`` on fallback).
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
import os
import time
from typing import Sequence

import httpx
from sqlalchemy import select

from . import db, geo
from .features import NEAREST_LIMIT, facility_indexes

DEFAULT_VALHALLA = "https://valhalla1.openstreetmap.de"
DEFAULT_OSRM = "https://router.project-osrm.org"
USER_AGENT = "UrbanLens-Bengaluru/3.0"
COSTING = {"walk": "pedestrian", "drive": "auto", "bicycle": "bicycle"}
OSRM_PROFILES = {"walk": "foot", "drive": "driving", "bicycle": "bike"}
FALLBACK_SPEEDS_KMH = {"walk": 4.8, "drive": 22.0, "bicycle": 14.0}
ISOCHRONE_MINUTES = (5, 10, 15, 20, 30)

ROUTING_SOURCE_NETWORK = "valhalla_road_network"
ROUTING_SOURCE_OSRM = "osrm_road_network"
ROUTING_SOURCE_FALLBACK = "straight_line_fallback"
METHOD_NETWORK = "valhalla_road_network"
METHOD_OSRM = "osrm_road_network"
METHOD_FALLBACK = "straight_line_approximation"
_RETRYABLE_STATUS = {429, 502, 503, 504}

NEAREST_ACCESS_SPECS: list[tuple[str, str, str]] = [
    ("hospital", "Hospital / Clinic", "Healthcare"),
    ("metro", "Metro Station", "Metro"),
    ("bus_stop", "Bus Stop", "Bus stops"),
    ("school", "School / Education", "Education"),
    ("pharmacy", "Pharmacy", "Pharmacies"),
    ("fire_station", "Fire Station", "Fire services"),
]
OPTIONAL_ACCESS_SPECS: dict[str, tuple[str, str, str]] = {
    "park": ("park", "Park / Green Space", "Parks & play"),
}
_ACCESS_ALIASES: dict[str, tuple[str, str, str]] = {
    **{k: (k, lbl, cat) for k, lbl, cat in NEAREST_ACCESS_SPECS},
    **{cat.lower(): (k, lbl, cat) for k, lbl, cat in NEAREST_ACCESS_SPECS},
    **OPTIONAL_ACCESS_SPECS,
    "parks & play": OPTIONAL_ACCESS_SPECS["park"],
    "parks": OPTIONAL_ACCESS_SPECS["park"],
}


def valhalla_url() -> str:
    return os.getenv("URBANLENS_VALHALLA", DEFAULT_VALHALLA).rstrip("/")


def osrm_url() -> str:
    return os.getenv("URBANLENS_OSRM", DEFAULT_OSRM).rstrip("/")


def valhalla_timeout() -> float:
    try:
        return max(1.0, float(os.getenv("URBANLENS_VALHALLA_TIMEOUT", "10.0")))
    except ValueError:
        return 10.0


def osrm_timeout() -> float:
    try:
        return max(1.0, float(os.getenv("URBANLENS_OSRM_TIMEOUT", "10.0")))
    except ValueError:
        return 10.0


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _ensure_cache_table() -> None:
    db.route_cache.create(db.engine, checkfirst=True)


def _validate_mode(mode: str) -> str:
    m = mode.strip().lower()
    if m == "cycle":
        m = "bicycle"
    if m not in COSTING:
        raise ValueError(f"Unsupported routing mode '{mode}'. Choose one of: {', '.join(COSTING)}")
    return m


def encode_polyline6(coords: Sequence[Sequence[float]], precision: int = 6) -> str:
    """Encode ``[[lat, lon], ...]`` into a Valhalla polyline6 string."""
    factor = 10 ** precision
    out: list[str] = []
    prev_lat = 0
    prev_lon = 0

    def _encode_val(v: int) -> None:
        sv = ~(v << 1) if v < 0 else (v << 1)
        while sv >= 0x20:
            out.append(chr((0x20 | (sv & 0x1F)) + 63))
            sv >>= 5
        out.append(chr(sv + 63))

    for lat, lon in coords:
        ilat = round(float(lat) * factor)
        ilon = round(float(lon) * factor)
        _encode_val(ilat - prev_lat)
        _encode_val(ilon - prev_lon)
        prev_lat, prev_lon = ilat, ilon
    return "".join(out)


def decode_polyline6(encoded: str, precision: int = 6) -> list[list[float]]:
    """Decode a Valhalla polyline6 string into ``[[lat, lon], ...]`` coordinates."""
    if not encoded:
        return []
    factor = 10 ** precision
    coords: list[list[float]] = []
    idx = 0
    lat = 0
    lon = 0
    n = len(encoded)
    while idx < n:
        for is_lon in (False, True):
            shift = 0
            result = 0
            while idx < n:
                b = ord(encoded[idx]) - 63
                idx += 1
                result |= (b & 0x1F) << shift
                shift += 5
                if b < 0x20:
                    break
            delta = ~(result >> 1) if (result & 1) else (result >> 1)
            if is_lon:
                lon += delta
            else:
                lat += delta
        coords.append([round(lat / factor, 6), round(lon / factor, 6)])
    return coords


def _route_cache_key(from_lat: float, from_lon: float, to_lat: float, to_lon: float, mode: str) -> str:
    raw = f"route|{mode}|{from_lat:.5f},{from_lon:.5f}->{to_lat:.5f},{to_lon:.5f}"
    return hashlib.sha256(raw.encode()).hexdigest()[:40]


def _iso_cache_key(lat: float, lon: float, mode: str, minutes: int) -> str:
    raw = f"iso|{mode}|{minutes}|{lat:.5f},{lon:.5f}"
    return hashlib.sha256(raw.encode()).hexdigest()[:40]


def _cache_get(cache_key: str) -> dict | None:
    _ensure_cache_table()
    with db.engine.connect() as conn:
        row = conn.execute(
            select(db.route_cache.c.payload, db.route_cache.c.routing_source).where(
                db.route_cache.c.cache_key == cache_key
            )
        ).first()
    if not row or not row[0]:
        return None
    payload = dict(row[0])
    if row[1] and "routing_source" not in payload:
        payload["routing_source"] = row[1]
    return payload


def _cache_get_many(keys: Sequence[str]) -> dict[str, dict]:
    if not keys:
        return {}
    _ensure_cache_table()
    with db.engine.connect() as conn:
        rows = conn.execute(
            select(
                db.route_cache.c.cache_key,
                db.route_cache.c.payload,
                db.route_cache.c.routing_source,
            ).where(db.route_cache.c.cache_key.in_(list(keys)))
        ).all()
    out: dict[str, dict] = {}
    for k, p, src in rows:
        if not p:
            continue
        payload = dict(p)
        if src and "routing_source" not in payload:
            payload["routing_source"] = src
        out[k] = payload
    return out


def _cache_put_rows(items: Sequence[dict]) -> None:
    if not items:
        return
    _ensure_cache_table()
    keys = [item["cache_key"] for item in items]
    with db.engine.begin() as conn:
        existing = set(
            conn.scalars(select(db.route_cache.c.cache_key).where(db.route_cache.c.cache_key.in_(keys)))
        )
        to_insert = [item for item in items if item["cache_key"] not in existing]
        if to_insert:
            conn.execute(db.route_cache.insert(), to_insert)


def _http_get_with_retry(url: str, *, params: dict | None, timeout: float) -> httpx.Response:
    """Issue a GET request with User-Agent and a brief single retry on transient 429/5xx."""
    last_err: Exception | None = None
    for attempt in range(2):
        try:
            resp = httpx.get(
                url,
                params=params,
                headers={"User-Agent": USER_AGENT},
                timeout=timeout,
            )
            resp.raise_for_status()
            return resp
        except httpx.HTTPStatusError as err:
            last_err = err
            if attempt == 0 and err.response is not None and err.response.status_code in _RETRYABLE_STATUS:
                time.sleep(0.35)
                continue
            raise
    assert last_err is not None
    raise last_err


def _fetch_valhalla_route(from_lat: float, from_lon: float, to_lat: float, to_lon: float, mode: str) -> dict:
    """Query Valhalla /route and return parsed polyline, road distance (m), and travel time (min)."""
    costing = COSTING[mode]
    body = {
        "locations": [{"lat": float(from_lat), "lon": float(from_lon)}, {"lat": float(to_lat), "lon": float(to_lon)}],
        "costing": costing,
        "units": "kilometers",
    }
    resp = _http_get_with_retry(
        valhalla_url() + "/route",
        params={"json": json.dumps(body)},
        timeout=valhalla_timeout(),
    )
    data = resp.json()
    trip = data["trip"]
    legs = trip["legs"]
    if not legs:
        raise ValueError("Valhalla returned no route legs")

    coords: list[list[float]] = []
    for leg in legs:
        shape = leg["shape"]
        pts = decode_polyline6(shape) if isinstance(shape, str) else [[float(p[0]), float(p[1])] for p in shape]
        if not pts:
            continue
        if coords and coords[-1] == pts[0]:
            coords.extend(pts[1:])
        else:
            coords.extend(pts)

    if len(coords) < 2:
        raise ValueError("Valhalla returned insufficient route coordinates")

    summary = trip.get("summary") or {}
    if "length" in summary and "time" in summary:
        length_val = float(summary["length"])
        time_sec = float(summary["time"])
    else:
        length_val = sum(float(l["summary"]["length"]) for l in legs)
        time_sec = sum(float(l["summary"]["time"]) for l in legs)

    units = trip.get("units", "kilometers")
    dist_m = length_val * 1609.344 if units == "miles" else length_val * 1000.0
    time_min = time_sec / 60.0

    return {
        "coordinates": coords,
        "road_distance_m": round(dist_m, 1),
        "travel_time_min": round(time_min, 1),
        "costing": costing,
        "routing_source": ROUTING_SOURCE_NETWORK,
    }


def _fetch_osrm_route(from_lat: float, from_lon: float, to_lat: float, to_lon: float, mode: str) -> dict:
    """Query OSRM /route/v1/{profile} and decode polyline6 geometry into [[lat, lon], ...]."""
    profile = OSRM_PROFILES[mode]
    url = f"{osrm_url()}/route/v1/{profile}/{float(from_lon)},{float(from_lat)};{float(to_lon)},{float(to_lat)}"
    resp = _http_get_with_retry(
        url,
        params={"overview": "full", "geometries": "polyline6"},
        timeout=osrm_timeout(),
    )
    data = resp.json()
    if data.get("code") and data["code"] != "Ok":
        raise ValueError(f"OSRM error: {data.get('code')}")
    routes = data.get("routes") or []
    if not routes:
        raise ValueError("OSRM returned no routes")
    first = routes[0]
    geom = first.get("geometry")
    coords = decode_polyline6(geom) if isinstance(geom, str) else [[float(p[1]), float(p[0])] for p in (geom or [])]
    if len(coords) < 2:
        raise ValueError("OSRM returned insufficient route coordinates")
    dist_m = float(first["distance"])
    time_sec = float(first["duration"])
    # Public OSRM demo servers often run a single car profile for all URL profiles;
    # if walk/bicycle speed is unrealistically fast, derive mode time along real road_distance_m.
    if dist_m > 0 and time_sec > 0:
        speed_kmh = (dist_m / time_sec) * 3.6
        if (mode == "walk" and speed_kmh > 8.5) or (mode == "bicycle" and speed_kmh > 25.0):
            time_sec = dist_m / (FALLBACK_SPEEDS_KMH[mode] * 1000.0 / 3600.0)
    return {
        "coordinates": coords,
        "road_distance_m": round(dist_m, 1),
        "travel_time_min": round(time_sec / 60.0, 1),
        "costing": COSTING[mode],
        "routing_source": ROUTING_SOURCE_OSRM,
    }


def _fetch_road_route(from_lat: float, from_lon: float, to_lat: float, to_lon: float, mode: str) -> dict:
    """Try Valhalla first, automatically falling back to OSRM before raising."""
    try:
        return _fetch_valhalla_route(from_lat, from_lon, to_lat, to_lon, mode)
    except (httpx.HTTPError, KeyError, ValueError, TypeError, IndexError):
        return _fetch_osrm_route(from_lat, from_lon, to_lat, to_lon, mode)


def _build_network_route_response(
    from_lat: float,
    from_lon: float,
    to_lat: float,
    to_lon: float,
    mode: str,
    straight_m: float,
    parsed: dict,
    cached: bool,
) -> dict:
    source = parsed.get("routing_source", ROUTING_SOURCE_NETWORK)
    is_osrm = source == ROUTING_SOURCE_OSRM
    return {
        "from": {"lat": round(float(from_lat), 6), "lon": round(float(from_lon), 6)},
        "to": {"lat": round(float(to_lat), 6), "lon": round(float(to_lon), 6)},
        "mode": mode,
        "costing": parsed.get("costing", COSTING[mode]),
        "coordinates": parsed["coordinates"],
        "road_distance_m": parsed["road_distance_m"],
        "straight_line_distance_m": straight_m,
        "travel_time_min": parsed["travel_time_min"],
        "routing_source": ROUTING_SOURCE_OSRM if is_osrm else ROUTING_SOURCE_NETWORK,
        "method": METHOD_OSRM if is_osrm else METHOD_NETWORK,
        "is_fallback": False,
        "confidence_reduced": False,
        "confidence": "road_network",
        "cached": cached,
        "label": "Road Network (OSM)" if is_osrm else "Road Network (OSM/Valhalla)",
        "note": (
            "Actual road-network route computed via OSRM over OpenStreetMap ways."
            if is_osrm
            else "Actual road-network route computed via Valhalla over OpenStreetMap ways."
        ),
    }


def _build_fallback_route_response(
    from_lat: float,
    from_lon: float,
    to_lat: float,
    to_lon: float,
    mode: str,
    straight_m: float,
    reason: str | None = None,
) -> dict:
    return {
        "from": {"lat": round(float(from_lat), 6), "lon": round(float(from_lon), 6)},
        "to": {"lat": round(float(to_lat), 6), "lon": round(float(to_lon), 6)},
        "mode": mode,
        "costing": COSTING[mode],
        "coordinates": [
            [round(float(from_lat), 6), round(float(from_lon), 6)],
            [round(float(to_lat), 6), round(float(to_lon), 6)],
        ],
        "road_distance_m": None,
        "straight_line_distance_m": straight_m,
        "travel_time_min": None,
        "routing_source": ROUTING_SOURCE_FALLBACK,
        "method": METHOD_FALLBACK,
        "is_fallback": True,
        "confidence_reduced": True,
        "confidence": "reduced",
        "cached": False,
        "label": "Straight-Line Fallback (Offline)",
        "note": (
            "Valhalla road-network routing unavailable; showing straight-line approximation with reduced confidence. "
            "Straight-line distance is never reported as road travel time."
        ) + (f" ({reason})" if reason else ""),
    }


def route(
    from_lat: float,
    from_lon: float,
    to_lat: float,
    to_lon: float,
    mode: str = "walk",
    allow_network: bool = True,
) -> dict:
    """Compute road-network route between two WGS84 points with SQLite caching and explicit fallback."""
    mode = _validate_mode(mode)
    straight_m = round(geo.haversine(from_lat, from_lon, to_lat, to_lon), 1)

    if straight_m < 1.0:
        return _build_network_route_response(
            from_lat,
            from_lon,
            to_lat,
            to_lon,
            mode,
            straight_m,
            {
                "coordinates": [
                    [round(float(from_lat), 6), round(float(from_lon), 6)],
                    [round(float(to_lat), 6), round(float(to_lon), 6)],
                ],
                "road_distance_m": 0.0,
                "travel_time_min": 0.0,
                "costing": COSTING[mode],
            },
            cached=False,
        )

    cache_key = _route_cache_key(from_lat, from_lon, to_lat, to_lon, mode)
    cached_payload = _cache_get(cache_key)
    if cached_payload is not None:
        return _build_network_route_response(
            from_lat, from_lon, to_lat, to_lon, mode, straight_m, cached_payload, cached=True
        )

    if allow_network:
        try:
            parsed = _fetch_road_route(from_lat, from_lon, to_lat, to_lon, mode)
            source = parsed.get("routing_source", ROUTING_SOURCE_NETWORK)
            _cache_put_rows([
                {
                    "cache_key": cache_key,
                    "kind": "route",
                    "mode": mode,
                    "from_lat": round(float(from_lat), 6),
                    "from_lon": round(float(from_lon), 6),
                    "to_lat": round(float(to_lat), 6),
                    "to_lon": round(float(to_lon), 6),
                    "minutes": None,
                    "routing_source": source,
                    "road_distance_m": parsed["road_distance_m"],
                    "travel_time_min": parsed["travel_time_min"],
                    "payload": parsed,
                    "created": _now(),
                }
            ])
            return _build_network_route_response(
                from_lat, from_lon, to_lat, to_lon, mode, straight_m, parsed, cached=False
            )
        except (httpx.HTTPError, KeyError, ValueError, TypeError, IndexError) as err:
            return _build_fallback_route_response(
                from_lat, from_lon, to_lat, to_lon, mode, straight_m, reason=type(err).__name__
            )

    return _build_fallback_route_response(from_lat, from_lon, to_lat, to_lon, mode, straight_m)


def _fetch_valhalla_isochrone(lat: float, lon: float, mode: str, minutes: int) -> list:
    costing = COSTING[mode]
    body = {
        "locations": [{"lat": float(lat), "lon": float(lon)}],
        "costing": costing,
        "contours": [{"time": int(minutes)}],
        "polygons": True,
    }
    resp = httpx.get(
        valhalla_url() + "/isochrone",
        params={"json": json.dumps(body)},
        headers={"User-Agent": USER_AGENT},
        timeout=max(valhalla_timeout(), 15.0),
    )
    resp.raise_for_status()
    geom = resp.json()["features"][0]["geometry"]
    return geom["coordinates"] if geom["type"] == "Polygon" else geom["coordinates"][0]


def isochrone(
    lat: float,
    lon: float,
    mode: str = "walk",
    minutes: int = 15,
    allow_network: bool = True,
) -> dict:
    """Return a single Valhalla network isochrone (or explicitly labelled straight-line buffer)."""
    mode = _validate_mode(mode)
    minutes = int(minutes)
    cache_key = _iso_cache_key(lat, lon, mode, minutes)
    cached_payload = _cache_get(cache_key)
    if cached_payload is not None and "rings" in cached_payload:
        return {
            "lat": round(float(lat), 6),
            "lon": round(float(lon), 6),
            "mode": mode,
            "costing": COSTING[mode],
            "minutes": minutes,
            "polygon": cached_payload["rings"],
            "routing_source": ROUTING_SOURCE_NETWORK,
            "method": METHOD_NETWORK,
            "is_fallback": False,
            "confidence_reduced": False,
            "cached": True,
            "label": f"{minutes}-minute {mode} isochrone (OSM/Valhalla)",
        }

    if allow_network:
        try:
            rings = _fetch_valhalla_isochrone(lat, lon, mode, minutes)
            _cache_put_rows([
                {
                    "cache_key": cache_key,
                    "kind": "isochrone",
                    "mode": mode,
                    "from_lat": round(float(lat), 6),
                    "from_lon": round(float(lon), 6),
                    "to_lat": None,
                    "to_lon": None,
                    "minutes": minutes,
                    "routing_source": ROUTING_SOURCE_NETWORK,
                    "road_distance_m": None,
                    "travel_time_min": float(minutes),
                    "payload": {"rings": rings},
                    "created": _now(),
                }
            ])
            return {
                "lat": round(float(lat), 6),
                "lon": round(float(lon), 6),
                "mode": mode,
                "costing": COSTING[mode],
                "minutes": minutes,
                "polygon": rings,
                "routing_source": ROUTING_SOURCE_NETWORK,
                "method": METHOD_NETWORK,
                "is_fallback": False,
                "confidence_reduced": False,
                "cached": False,
                "label": f"{minutes}-minute {mode} isochrone (OSM/Valhalla)",
            }
        except (httpx.HTTPError, KeyError, ValueError, TypeError, IndexError):
            pass

    radius_m = FALLBACK_SPEEDS_KMH[mode] * 1000.0 * minutes / 60.0
    x, y = geo.to_utm(lat, lon)
    ring = [geo.from_utm(px, py) for px, py in geo.circle(x, y, radius_m, 48)]
    rings = [[[round(lo, 6), round(la, 6)] for la, lo in ring + ring[:1]]]
    return {
        "lat": round(float(lat), 6),
        "lon": round(float(lon), 6),
        "mode": mode,
        "costing": COSTING[mode],
        "minutes": minutes,
        "polygon": rings,
        "routing_source": ROUTING_SOURCE_FALLBACK,
        "method": METHOD_FALLBACK,
        "is_fallback": True,
        "confidence_reduced": True,
        "cached": False,
        "label": f"{minutes}-minute {mode} · straight-line buffer {round(radius_m / 1000.0, 2)} km",
    }


def isochrones(
    lat: float,
    lon: float,
    mode: str = "walk",
    minutes_list: Sequence[int] = ISOCHRONE_MINUTES,
    allow_network: bool = True,
) -> dict:
    """Return multi-band network isochrones (5, 10, 15, 20, 30 min) for walk, drive, or bicycle."""
    mode = _validate_mode(mode)
    bands = [isochrone(lat, lon, mode=mode, minutes=int(m), allow_network=allow_network) for m in minutes_list]
    sources = {b["routing_source"] for b in bands}
    any_fb = any(b["is_fallback"] for b in bands)
    overall_source = next(iter(sources)) if len(sources) == 1 else "mixed"
    return {
        "lat": round(float(lat), 6),
        "lon": round(float(lon), 6),
        "mode": mode,
        "contours": [int(m) for m in minutes_list],
        "routing_source": overall_source,
        "method": METHOD_FALLBACK if any_fb and overall_source != "mixed" else (METHOD_NETWORK if not any_fb else "mixed"),
        "is_fallback": any_fb,
        "confidence_reduced": any_fb,
        "isochrones": bands,
    }


def _resolve_access_specs(categories: Sequence[str] | None) -> list[tuple[str, str, str]]:
    if not categories:
        return list(NEAREST_ACCESS_SPECS)
    resolved: list[tuple[str, str, str]] = []
    seen_keys: set[str] = set()
    for raw in categories:
        token = raw.strip().lower()
        if not token:
            continue
        spec = _ACCESS_ALIASES.get(token)
        if spec is None:
            raise ValueError(f"Unknown nearest-access category '{raw}'.")
        if spec[0] not in seen_keys:
            resolved.append(spec)
            seen_keys.add(spec[0])
    return resolved or list(NEAREST_ACCESS_SPECS)


def nearest_access(
    lat: float,
    lon: float,
    mode: str = "walk",
    categories: Sequence[str] | None = None,
    allow_network: bool = True,
) -> dict:
    """Compute actual road routes and travel times from (lat, lon) to nearest key facilities."""
    mode = _validate_mode(mode)
    specs = _resolve_access_specs(categories)
    x, y = geo.to_utm(lat, lon)
    _, cat_idx = facility_indexes()

    targets: list[dict] = []
    for key, label, osm_cat in specs:
        idx = cat_idx.get(osm_cat)
        row, straight_utm = idx.nearest(x, y, NEAREST_LIMIT) if idx else (None, None)
        if row is None:
            targets.append({
                "key": key,
                "label": label,
                "category": osm_cat,
                "found": False,
            })
            continue
        straight_m = round(geo.haversine(lat, lon, row["lat"], row["lon"]), 1)
        ck = _route_cache_key(lat, lon, row["lat"], row["lon"], mode)
        targets.append({
            "key": key,
            "label": label,
            "category": osm_cat,
            "found": True,
            "row": row,
            "straight_m": straight_m,
            "cache_key": ck,
        })

    cache_keys = [t["cache_key"] for t in targets if t["found"]]
    cached_map = _cache_get_many(cache_keys)

    to_fetch = [t for t in targets if t["found"] and t["cache_key"] not in cached_map and t["straight_m"] >= 1.0]
    fetched: dict[str, dict] = {}
    fetch_errors: dict[str, str] = {}

    if allow_network and to_fetch:
        def _worker(t: dict) -> tuple[str, dict | None, str | None]:
            r = t["row"]
            try:
                parsed = _fetch_road_route(lat, lon, r["lat"], r["lon"], mode)
                return t["cache_key"], parsed, None
            except (httpx.HTTPError, KeyError, ValueError, TypeError, IndexError) as err:
                return t["cache_key"], None, type(err).__name__

        with ThreadPoolExecutor(max_workers=min(2, len(to_fetch))) as pool:
            for ck, parsed, err_name in pool.map(_worker, to_fetch):
                if parsed is not None:
                    fetched[ck] = parsed
                elif err_name:
                    fetch_errors[ck] = err_name

        if fetched:
            now_iso = _now()
            cache_rows = []
            seen_ck: set[str] = set()
            for t in to_fetch:
                ck = t["cache_key"]
                if ck in fetched and ck not in seen_ck:
                    seen_ck.add(ck)
                    parsed = fetched[ck]
                    r = t["row"]
                    cache_rows.append({
                        "cache_key": ck,
                        "kind": "route",
                        "mode": mode,
                        "from_lat": round(float(lat), 6),
                        "from_lon": round(float(lon), 6),
                        "to_lat": round(float(r["lat"]), 6),
                        "to_lon": round(float(r["lon"]), 6),
                        "minutes": None,
                        "routing_source": parsed.get("routing_source", ROUTING_SOURCE_NETWORK),
                        "road_distance_m": parsed["road_distance_m"],
                        "travel_time_min": parsed["travel_time_min"],
                        "payload": parsed,
                        "created": now_iso,
                    })
            _cache_put_rows(cache_rows)

    facilities: list[dict] = []
    for t in targets:
        if not t["found"]:
            facilities.append({
                "key": t["key"],
                "label": t["label"],
                "category": t["category"],
                "found": False,
                "name": None,
                "address": "",
                "lat": None,
                "lon": None,
                "straight_line_distance_m": None,
                "road_distance_m": None,
                "travel_time_min": None,
                "coordinates": [],
                "routing_source": None,
                "method": None,
                "is_fallback": False,
                "confidence_reduced": False,
                "cached": False,
            })
            continue

        r = t["row"]
        ck = t["cache_key"]
        straight_m = t["straight_m"]

        if straight_m < 1.0:
            route_res = _build_network_route_response(
                lat,
                lon,
                r["lat"],
                r["lon"],
                mode,
                straight_m,
                {
                    "coordinates": [[round(float(lat), 6), round(float(lon), 6)], [round(r["lat"], 6), round(r["lon"], 6)]],
                    "road_distance_m": 0.0,
                    "travel_time_min": 0.0,
                    "costing": COSTING[mode],
                },
                cached=False,
            )
        elif ck in cached_map:
            route_res = _build_network_route_response(
                lat, lon, r["lat"], r["lon"], mode, straight_m, cached_map[ck], cached=True
            )
        elif ck in fetched:
            route_res = _build_network_route_response(
                lat, lon, r["lat"], r["lon"], mode, straight_m, fetched[ck], cached=False
            )
        else:
            route_res = _build_fallback_route_response(
                lat, lon, r["lat"], r["lon"], mode, straight_m, reason=fetch_errors.get(ck)
            )

        facilities.append({
            "key": t["key"],
            "label": t["label"],
            "category": t["category"],
            "found": True,
            "name": r["name"],
            "address": r.get("address", ""),
            "lat": r["lat"],
            "lon": r["lon"],
            "straight_line_distance_m": route_res["straight_line_distance_m"],
            "road_distance_m": route_res["road_distance_m"],
            "travel_time_min": route_res["travel_time_min"],
            "coordinates": route_res["coordinates"],
            "routing_source": route_res["routing_source"],
            "method": route_res["method"],
            "is_fallback": route_res["is_fallback"],
            "confidence_reduced": route_res["confidence_reduced"],
            "cached": route_res["cached"],
        })

    active = [f for f in facilities if f["found"]]
    sources = {f["routing_source"] for f in active}
    any_fb = any(f["is_fallback"] for f in active)
    if not active:
        overall_source = ROUTING_SOURCE_NETWORK
        overall_method = METHOD_NETWORK
        overall_label = "Road Network (OSM/Valhalla)"
        overall_note = "All routes computed on OpenStreetMap road networks (cached in SQLite)."
    elif any_fb:
        overall_source = ROUTING_SOURCE_FALLBACK if len(sources) == 1 else "mixed"
        overall_method = METHOD_FALLBACK if overall_source == ROUTING_SOURCE_FALLBACK else "mixed"
        overall_label = "Straight-Line Fallback (Offline)"
        overall_note = (
            "One or more routes fell back to straight-line approximation because Valhalla and OSRM were unreachable. "
            "Straight-line distances are never presented as road travel times."
        )
    elif sources == {ROUTING_SOURCE_NETWORK}:
        overall_source = ROUTING_SOURCE_NETWORK
        overall_method = METHOD_NETWORK
        overall_label = "Road Network (OSM/Valhalla)"
        overall_note = "All routes computed on OpenStreetMap road networks via Valhalla (cached in SQLite)."
    else:
        overall_source = ROUTING_SOURCE_OSRM
        overall_method = METHOD_OSRM
        overall_label = "Road Network (OSM)"
        overall_note = (
            "All routes computed on OpenStreetMap road networks via OSRM (cached in SQLite)."
            if sources == {ROUTING_SOURCE_OSRM}
            else "All routes computed on OpenStreetMap road networks via Valhalla/OSRM (cached in SQLite)."
        )

    return {
        "lat": round(float(lat), 6),
        "lon": round(float(lon), 6),
        "mode": mode,
        "routing_source": overall_source,
        "method": overall_method,
        "is_fallback": any_fb,
        "confidence_reduced": any_fb,
        "confidence": "reduced" if any_fb else "road_network",
        "label": overall_label,
        "note": overall_note,
        "facilities": facilities,
    }
