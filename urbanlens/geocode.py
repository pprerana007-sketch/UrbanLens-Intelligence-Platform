"""Explicit, rate-limited Bengaluru place lookup with a persistent local cache."""
from hashlib import sha256
from pathlib import Path
from threading import Lock
from time import monotonic, time
import json
import os
import httpx

from .db import db_path

lock = Lock()
last_call = -10.0

def find_places(query):
    global last_call
    if len(query) < 3:
        return []
    cache_dir = db_path / "place-cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    key = sha256(query.casefold().encode()).hexdigest()
    cache = cache_dir / (key + ".json")
    with lock:
        if cache.exists() and time() - cache.stat().st_mtime < 30*86400:
            return json.loads(cache.read_text(encoding="utf-8"))
        if monotonic() - last_call < 1.1:
            raise TimeoutError("Place search rate limit")
        try:
            response = httpx.get(
                os.getenv("URBANLENS_GEOCODER","https://nominatim.openstreetmap.org/search"),
                params=dict(q=query,format="jsonv2",countrycodes="in",bounded=1,
                            viewbox="77.38,13.23,77.95,12.72",limit=8,addressdetails=1,
                            **{"accept-language":"en,kn"}),
                headers={"User-Agent":"UrbanLens-Local/2.0 (Bengaluru civic data; explicit place search)"},
                timeout=9,
            )
            response.raise_for_status()
        finally:
            last_call = monotonic()
        places = [
            dict(name=(p.get("name") or p["display_name"].split(",")[0])[:85],
                 address=p["display_name"],lat=float(p["lat"]),lon=float(p["lon"]))
            for p in response.json()
            if 12.72 <= float(p["lat"]) <= 13.23 and 77.38 <= float(p["lon"]) <= 77.95
        ]
        cache.write_text(json.dumps(places,ensure_ascii=False),encoding="utf-8")
        return places

def reverse_location(lat, lon):
    global last_call
    cache_dir = db_path / "place-cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache = cache_dir / f"near-{lat:.6f}-{lon:.6f}.json"
    with lock:
        if cache.exists() and time() - cache.stat().st_mtime < 30*86400:
            return json.loads(cache.read_text(encoding="utf-8"))
        if monotonic() - last_call < 1.1:
            raise TimeoutError("Place search rate limit")
        try:
            res = httpx.get(
                os.getenv("URBANLENS_REVERSE_GEOCODER","https://nominatim.openstreetmap.org/reverse"),
                params=dict(lat=lat,lon=lon,format="jsonv2",zoom=17,**{"accept-language":"en,kn"}),
                headers={"User-Agent":"UrbanLens-Local/2.0 (Bengaluru civic data; explicit reverse lookup)"},
                timeout=9,
            )
            res.raise_for_status()
        finally:
            last_call = monotonic()
        address = res.json().get("display_name")
        result = {"address": address}
        cache.write_text(json.dumps(result,ensure_ascii=False),encoding="utf-8")
        return result
