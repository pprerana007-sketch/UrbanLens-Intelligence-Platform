"""Read bundled civic layers and spatially join records to a study centre."""
from functools import lru_cache
from pathlib import Path
from math import ceil, cos, radians, hypot
import csv
import gzip
import json
import re
from .analysis import distance, RADIUS

DATA = Path(__file__).with_name("public")
FLOOD = "https://data.opencity.in/dataset/flooding-locations-in-bengaluru-urban"
DRAINS = "https://www.neervazhvu.org/bangalore/flood-risk"
WARD = "https://www.gba.karnataka.gov.in/KnowYourNewCorporation/index.html"
OSM = "https://www.openstreetmap.org/copyright"
WATER = "https://data.opencity.in/dataset/bwssb-water-supply-lines-map-of-bengaluru"
AIR = "https://www.opendata.benscl.com/wss/getaqidata.htm"
CIVIC = "https://data.kaun.city/bengaluru/wards/"

@lru_cache(maxsize=None)
def load(name):
    path = DATA / (name + ".json.gz")
    if not path.exists():
        return []
    with gzip.open(path, "rt", encoding="utf-8") as file:
        return json.load(file)

def slug(value):
    return re.sub(r"[^a-z0-9]+", "-", value.casefold()).strip("-")

def ward_catalog():
    return [dict(id=w["id"], name=w["name"], region=w["corporation"], lat=w["lat"],
                 lon=w["lon"], aliases=f'ward {w["number"]} {w["corporation"]}')
            for w in load("wards")]

def inside_ring(lon, lat, ring):
    inside = False
    prev_x, prev_y = ring[-1]
    for x, y in ring:
        if (y > lat) != (prev_y > lat) and lon < (prev_x-x)*(lat-y)/(prev_y-y)+x:
            inside = not inside
        prev_x, prev_y = x, y
    return inside

def get_ward(lat, lon):
    for w in load("wards"):
        west, south, east, north = w["bbox"]
        if west <= lon <= east and south <= lat <= north:
            if any(inside_ring(lon,lat,p[0]) and not any(inside_ring(lon,lat,hole) for hole in p[1:])
                   for p in w["polygons"]):
                return {k:w[k] for k in ("id","name","number","corporation")} | dict(url=WARD, dataset=CIVIC)
    return None

def line_distance(line, lat, lon):
    scale_x = 111195*cos(radians(lat))
    scale_y = 111195
    nearest = float("inf")
    for (a,b),(c,d) in zip(line,line[1:]):
        x,y=(a-lon)*scale_x,(b-lat)*scale_y
        dx,dy=(c-a)*scale_x,(d-b)*scale_y
        denom=dx*dx+dy*dy
        t=max(0,min(1,-(x*dx+y*dy)/denom)) if denom else 0
        nearest=min(nearest,hypot(x+t*dx,y+t*dy))
    return nearest

@lru_cache(maxsize=1)
def air_stations():
    with (DATA / "aqi.csv").open(newline="",encoding="utf-8") as file:
        return [dict(row,lat=float(row["lat"]),lon=float(row["lon"]),aqi=int(row["aqi"]))
                for row in csv.DictReader(file)]

def nearest_water(lat,lon):
    rows = []
    for item in load("water"):
        west,south,east,north = item["bbox"]
        if west-.014 <= lon <= east+.014 and south-.014 <= lat <= north+.014:
            m = line_distance(item["line"],lat,lon)
            if m <= RADIUS:
                rows.append(dict(metres=round(m),line=item["line"],kind="water"))
    return sorted(rows,key=lambda row: row["metres"])[:25]

def civic_at(lat, lon):
    flood = []
    for item in load("flood"):
        m = round(distance(lat, lon, item["lat"], item["lon"]))
        if m <= 3000:
            flood.append(dict(item, metres=m))
    flood.sort(key=lambda row: row["metres"])
    drains = []
    for item in load("drains"):
        west,south,east,north = item["bbox"]
        if west-.017 <= lon <= east+.017 and south-.015 <= lat <= north+.015:
            m = line_distance(item["line"],lat,lon)
            if m <= RADIUS:
                drains.append(dict(kind=item["kind"],metres=round(m),line=item["line"]))
    drains.sort(key=lambda row:row["metres"])
    stations = sorted((dict(p,metres=round(distance(lat,lon,p["lat"],p["lon"]))) for p in air_stations()),
                      key=lambda row: row["metres"])
    return dict(water=nearest_water(lat,lon),water_url=WATER,air=stations[:3],air_url=AIR,
                ward=get_ward(lat,lon), flood=flood, drains=drains[:35],
                flood_total=len(load("flood")), drain_total=len(load("drains")),
                flood_url=FLOOD, drain_url=DRAINS)

@lru_cache(maxsize=1)
def facility_index():
    buckets = {}
    for row in load("facilities"):
        buckets.setdefault((int(row["lat"]*100),int(row["lon"]*100)),[]).append(row)
    return buckets

def facilities_at(lat, lon, radius=RADIUS):
    buckets = facility_index()
    rows = []
    blocks = ceil(radius/1050)
    for y in range(int(lat*100)-blocks,int(lat*100)+blocks+1):
        for x in range(int(lon*100)-blocks,int(lon*100)+blocks+1):
            for row in buckets.get((y,x),[]):
                if distance(lat,lon,row["lat"],row["lon"]) <= radius:
                    rows.append(row)
    return rows

def facility_metadata():
    return load("facility_metadata") or {}
