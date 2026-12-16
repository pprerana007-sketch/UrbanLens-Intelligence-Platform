from collections import Counter
from datetime import datetime, timedelta, timezone
from math import pi

from sqlalchemy import select

from . import analysis as an, db, buyer, public_data

def refresh(conn, area):
    key = area["id"]
    existing = conn.execute(select(db.snapshots).where(db.snapshots.c.area == key)).mappings().first()
    if existing and datetime.fromisoformat(existing["updated"]) > datetime.now(timezone.utc)-timedelta(hours=24):
        return
    result = an.osm(area)
    points, roads, source_date = result[:3]
    extra = result[3] if len(result) > 3 else {}
    payload = dict(points=db.nearby(conn,points,area["lat"],area["lon"],an.RADIUS),roads=roads,source_date=source_date,**extra)
    conn.execute(db.snapshot_history.insert().values(area=key,updated=an.now(),source_date=source_date,road_km=roads,
                 counts=dict(Counter(p["category"] for p in payload["points"]))))
    if existing:
        conn.execute(db.snapshots.update().where(db.snapshots.c.area == key).values(updated=an.now(),payload=payload))
    else:
        conn.execute(db.snapshots.insert().values(area=key,updated=an.now(),payload=payload))

def dashboard(conn, area, mode):
    key = area["id"]
    snapshot = conn.execute(select(db.snapshots).where(db.snapshots.c.area == key)).mappings().first()
    risks, updated, source_date, green = {}, None, None, None
    metadata = public_data.facility_metadata()
    if snapshot:
        payload = snapshot["payload"]
        points, road_km, updated = payload["points"], payload["roads"], snapshot["updated"]
        source_date = payload.get("source_date")
        source = "OpenStreetMap contributors · local Overpass snapshot"
    else:
        points = public_data.facilities_at(area["lat"],area["lon"])
        road_km = None
        source_date = metadata.get("date")
        source = metadata.get("label","No local facility snapshot") if points else "No named facility matches in the bundled extract"
    points = sorted(
        (dict(p, metres=round(an.distance(area["lat"],area["lon"],p["lat"],p["lon"]))) for p in points),
        key=lambda p: p["metres"],
    )
    available = bool(points) or bool(snapshot)
    civic = public_data.civic_at(area["lat"],area["lon"])
    counts = Counter(p["category"] for p in points)
    access = {}
    extended = None
    for category in ("Metro","Rail stations","Bus stops","Healthcare","Fire services","Police"):
        point = next((p for p in points if p["category"] == category),None)
        if point is None:
            if extended is None:
                extended = sorted(
                    (dict(p, metres=round(an.distance(area["lat"],area["lon"],p["lat"],p["lon"])))
                     for p in public_data.facilities_at(area["lat"],area["lon"],5000)),
                    key=lambda p: p["metres"],
                )
            point = next((p for p in extended if p["category"] == category),None)
        access[category] = point
    def nearest(category):
        return access[category]["metres"] if access[category] else None
    issues = [dict(row, source="User report · unverified")
              for row in conn.execute(select(db.reports).where(db.reports.c.area == key).order_by(db.reports.c.id.desc()).limit(150)).mappings()]
    records = {name: [dict(row) for row in conn.execute(select(table).where(table.c.area == key)).mappings()]
               for name,table in db.evidence.items()}
    return dict(area=area,mode=mode,source=source,updated=updated,source_date=source_date,available=available,
                radius=an.RADIUS,outline=an.ring(area),points=points,counts={k: counts[k] if available and (snapshot or k not in an.LIVE_ONLY) else None for k in an.TAGS},
                infrastructure=dict(road_km=road_km,road_density=round(road_km/(pi*1.5**2),2) if road_km is not None else None,
                                    metro=nearest("Metro"),bus=nearest("Bus stops")),
                environment=dict(green=green,water=counts["Water bodies"] if available else None),
                risks=risks,issues=issues,records=records,civic=civic,buyer=buyer.checklist(),
                facility_source=metadata.get("url") if not snapshot else public_data.OSM, access=access)
