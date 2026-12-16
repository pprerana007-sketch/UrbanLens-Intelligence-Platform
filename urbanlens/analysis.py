import math
import os
from datetime import datetime, timezone

import httpx

RADIUS = 1500
TAGS = {
    "Healthcare": ('amenity', 'hospital|clinic|doctors'),
    "Education": ('amenity', 'school|college|university|kindergarten'),
    "Parks & play": ('leisure', 'park|playground|garden'),
    "Groceries": ('shop', 'supermarket|convenience|greengrocer'),
    "Shopping": ('shop', 'mall|department_store'),
    "Food & drink": ('amenity', 'restaurant|cafe|fast_food'),
    "Banks & ATMs": ('amenity', 'bank|atm'),
    "Police": ('amenity', 'police'),
    "Fire services": ('amenity', 'fire_station'),
    "Metro": ('station', 'subway'),
    "Bus stops": ('highway', 'bus_stop'),
    "Public facilities": ('amenity', 'library|community_centre|toilets|post_office|drinking_water'),
    "Pharmacies": ('amenity', 'pharmacy'),
    "Childcare": ('amenity', 'childcare'),
    "Rail stations": ('railway', 'station|halt'),
    "Fuel and charging": ('amenity', 'fuel|charging_station'),
    "Fitness": ('leisure', 'fitness_centre|sports_centre|swimming_pool'),
    "Places of worship": ('amenity', 'place_of_worship'),
    "Veterinary": ('amenity', 'veterinary'),
    "Employment hubs": ('landuse', 'commercial|industrial'),
    "Waste and sewage": ('man_made', 'wastewater_plant'),
    "Water bodies": ('natural', 'water'),
    # Live-only categories (not in the bundled extract): used by commercial scoring after a refresh.
    "Parking": ('amenity', 'parking'),
    "Clothing & retail": ('shop', 'clothes|shoes|boutique|fashion|jewelry|bag'),
    "Electronics": ('shop', 'electronics|mobile_phone|computer|appliance'),
    "Salons & beauty": ('shop', 'hairdresser|beauty|cosmetics'),
    "Offices": ('office', 'company|it|coworking|corporate|financial|insurance|consulting|estate_agent'),
}
LIVE_ONLY = {"Parking", "Clothing & retail", "Electronics", "Salons & beauty", "Offices"}
ARTERIAL = {"motorway", "trunk", "primary", "secondary"}
def classify(tags):
    category = next((category for category, (key, values) in TAGS.items()
                     if tags.get(key) in values.split("|")), None)
    if category == "Rail stations" and tags.get("station") == "subway":
        return "Metro"
    return category

def place_fields(tags):
    name = tags.get("name:en") or tags.get("name") or tags.get("brand") or tags.get("operator")
    street = " ".join(filter(None, [tags.get("addr:housenumber"), tags.get("addr:street") or tags.get("addr:place")]))
    pieces = [street, tags.get("addr:suburb"), tags.get("addr:city"), tags.get("addr:postcode")]
    return dict(name=name, address=tags.get("addr:full") or ", ".join(dict.fromkeys(filter(None, pieces))),
                street=tags.get("addr:street") or tags.get("addr:place") or "",
                phone=tags.get("contact:phone") or tags.get("phone") or "",
                hours=tags.get("opening_hours") or "")

def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

def distance(lat1, lon1, lat2, lon2):
    a = math.sin(math.radians(lat2-lat1)/2)**2 + math.cos(math.radians(lat1))*math.cos(math.radians(lat2))*math.sin(math.radians(lon2-lon1)/2)**2
    return 12742000 * math.asin(min(1, math.sqrt(a)))

def offset(lat, lon, metres, angle):
    return [lat + metres * math.cos(angle)/111195,
            lon + metres * math.sin(angle)/(111195*math.cos(math.radians(lat)))]

def ring(a):
    return [offset(a["lat"], a["lon"], RADIUS, i * math.tau / 48) for i in range(49)]

def osm(a):
    lat, lon = a["lat"], a["lon"]
    # Bounding-box selectors are quicker on public servers. The database
    # applies the exact radial filter to the returned facility centres.
    pad = RADIUS / 108000
    scope = f"({lat-pad:.5f},{lon-pad:.5f},{lat+pad:.5f},{lon+pad:.5f})"
    grouped = {}
    for key, values in TAGS.values():
        grouped.setdefault(key, []).append(values)
    places = "".join(f'nwr["{key}"~"^({"|".join(groups)})$"]["name"]{scope};'
                     for key,groups in grouped.items())
    road_filter = "motorway|trunk|primary|secondary|tertiary|unclassified|residential|living_street|service"
    query = (f'[out:json][timeout:25];({places});out center;'
             f'way["highway"~"^({road_filter})$"]{scope};out geom;')
    r = httpx.get(
        os.getenv("URBANLENS_OVERPASS","https://maps.mail.ru/osm/tools/overpass/api/interpreter"),
        params={"data": query},headers={"User-Agent":"UrbanLens-Local/2.0"},timeout=36,
    )
    r.raise_for_status()
    payload = r.json()
    if "remark" in payload:
        raise ValueError("Overpass did not complete its query")
    points, roads, arterial = [], 0.0, None
    for elem in payload["elements"]:
        tags = elem.get("tags",{})
        geom = elem.get("geometry",[])
        if elem["type"] == "way" and tags.get("highway") and geom:
            for u,v in zip(geom,geom[1:]):
                if distance(lat,lon,(u["lat"]+v["lat"])/2,(u["lon"]+v["lon"])/2) <= RADIUS:
                    roads += distance(u["lat"],u["lon"],v["lat"],v["lon"])/1000
            if tags["highway"] in ARTERIAL:
                d = min(distance(lat,lon,p["lat"],p["lon"]) for p in geom)
                arterial = d if arterial is None else min(arterial,d)
        cat = classify(tags)
        if not cat:
            continue
        if "lat" in elem or "center" in elem:
            pos = elem.get("center",elem)
        else:
            if not geom:
                geom = [g for m in elem.get("members",[]) for g in (m.get("geometry") or ([m] if "lat" in m else []))]
            if not geom:
                continue
            pos = {k: sum(p[k] for p in geom)/len(geom) for k in ("lat","lon")}
        fields = place_fields(tags)
        if fields["name"]:
            points.append(dict(category=cat, **fields, lat=pos["lat"], lon=pos["lon"],
                               osm_id=f'{elem["type"]}/{elem["id"]}'))
    # arterial distance is to the nearest mapped vertex (an upper bound of the true distance)
    return points, round(roads,2), payload.get("osm3s",{}).get("timestamp_osm_base"), \
        dict(arterial_m=round(arterial,1) if arterial is not None else None)
