import csv
import os
import re
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import (Column, Float, ForeignKey, Integer, JSON, MetaData,
                        String, Table, Text, create_engine, inspect, select, text)

ROOT = Path(__file__).resolve().parents[1]
db_path = Path(os.getenv("URBANLENS_DATA", str(ROOT / "data")))
url = os.getenv("DATABASE_URL")
if not url:
    db_path.mkdir(parents=True, exist_ok=True)
    url = f"sqlite:///{db_path / 'urbanlens.sqlite3'}"
engine = create_engine(url, pool_pre_ping=True)
meta = MetaData()
areas = Table("localities", meta, Column("id", String(100), primary_key=True),
              Column("name", String(100)), Column("region", String(40)),
              Column("lat", Float), Column("lon", Float), Column("aliases", String(200)))
snapshots = Table("osm_snapshots", meta, Column("area", ForeignKey("localities.id"), primary_key=True),
                  Column("updated", String(40)), Column("payload", JSON))
accounts = Table("accounts", meta, Column("email", String(254), primary_key=True),
                 Column("password", Text))
sessions = Table("sessions", meta, Column("token", String(64), primary_key=True),
                 Column("email", ForeignKey("accounts.email")), Column("expires", Float))
reports = Table("urban_problem_reports", meta, Column("id", Integer, primary_key=True),
                Column("area", ForeignKey("localities.id")), Column("category", String(50)),
                Column("description", Text), Column("lat", Float), Column("lon", Float),
                Column("created", String(40)))
comparisons = Table("locality_comparisons", meta, Column("id", Integer, primary_key=True),
                    Column("email", ForeignKey("accounts.email")), Column("areas", JSON),
                    Column("created", String(40)))
# These tables support separately sourced evidence. No rows are fabricated.
evidence = {}
for name in ("locality_boundaries", "infrastructure", "environment",
             "historical_flood_records", "official_problem_records", "risk_predictions"):
    evidence[name] = Table(name, meta, Column("id", Integer, primary_key=True),
                           Column("area", ForeignKey("localities.id")), Column("source", Text),
                           Column("observed", String(40)), Column("payload", JSON))

# --- Intelligence platform tables (v3). create_all adds them to existing databases. ---
def _t(name, *cols):
    return Table(name, meta, Column("id", Integer, primary_key=True), *cols)

saved_locations = _t("saved_locations", Column("owner", String(254), index=True), Column("name", String(100)),
                     Column("lat", Float), Column("lon", Float), Column("kind", String(20)),
                     Column("category", String(40)), Column("notes", Text), Column("created", String(40)),
                     Column("updated", String(40)))
user_preferences = Table("user_preferences", meta, Column("owner", String(254), primary_key=True),
                         Column("payload", JSON), Column("updated", String(40)))
assessments = _t("assessments", Column("kind", String(20)), Column("category", String(40)),
                 Column("lat", Float), Column("lon", Float), Column("name", String(100)),
                 Column("score", Float), Column("risk_adjusted", Float), Column("confidence", Float),
                 Column("coverage", Float), Column("config_version", String(40)), Column("created", String(40)))
assessment_factors = _t("assessment_factors", Column("assessment", ForeignKey("assessments.id"), index=True),
                        Column("parameter", String(40)), Column("weight", Float), Column("score", Float),
                        Column("contribution", Float), Column("coverage", Float))
simulation_scenarios = _t("simulation_scenarios", Column("owner", String(254)), Column("name", String(100)),
                          Column("lat", Float), Column("lon", Float), Column("kind", String(20)),
                          Column("category", String(40)), Column("scenarios", JSON), Column("original", Float),
                          Column("simulated", Float), Column("created", String(40)))
recommendation_results = _t("recommendation_results", Column("kind", String(20)), Column("category", String(40)),
                            Column("weights", JSON), Column("results", JSON), Column("created", String(40)))
grid_cells = Table("grid_cells", meta, Column("id", String(20), primary_key=True), Column("lat", Float),
                   Column("lon", Float), Column("ward", String(100)), Column("bounds", JSON),
                   Column("residential", Float), Column("population", Float), Column("flood", Float),
                   Column("cell_m", Integer))
business_categories = Table("business_categories", meta, Column("key", String(40), primary_key=True),
                            Column("name", String(80)), Column("weights", JSON), Column("competitors", JSON),
                            Column("complementary", JSON))
dataset_metadata = Table("dataset_metadata", meta, Column("key", String(40), primary_key=True),
                         Column("name", Text), Column("source", Text), Column("url", Text),
                         Column("collected", String(40)), Column("updated", String(40)), Column("coverage", Text),
                         Column("resolution", Text), Column("attributes", Text), Column("limitations", Text),
                         Column("reliability", Float), Column("year", Integer), Column("licence", Text),
                         Column("published", String(40)), Column("data_type", String(30)),
                         Column("status", String(30)))
data_confidence_metrics = _t("data_confidence_metrics", Column("dataset", ForeignKey("dataset_metadata.key")),
                             Column("component", String(30)), Column("value", Float), Column("computed", String(40)))
population_indicators = _t("population_indicators", Column("ward_no", Integer), Column("name", String(100)),
                           Column("population", Integer), Column("households", Integer), Column("workers", Integer),
                           Column("literate", Integer), Column("area_km2", Float), Column("census_year", Integer),
                           Column("year", Integer), Column("source", Text), Column("licence", Text),
                           Column("published", String(40)), Column("data_type", String(30)),
                           Column("dataset_key", String(40)), Column("area_id", String(100)))
environmental_observations = _t("environmental_observations", Column("station", String(100)),
                                Column("agency", String(20)), Column("lat", Float), Column("lon", Float),
                                Column("metric", String(20)), Column("value", Float), Column("observed", String(40)),
                                Column("source", Text))
flood_observations = _t("flood_observations", Column("name", String(200)), Column("record_type", String(40)),
                        Column("lat", Float), Column("lon", Float), Column("observed", String(40)), Column("source", Text))
snapshot_history = _t("snapshot_history", Column("area", ForeignKey("localities.id"), index=True),
                      Column("updated", String(40)), Column("source_date", String(40)), Column("counts", JSON),
                      Column("road_km", Float))
route_cache = Table("route_cache", meta,
                    Column("cache_key", String(64), primary_key=True),
                    Column("kind", String(20), index=True),
                    Column("mode", String(20)),
                    Column("from_lat", Float),
                    Column("from_lon", Float),
                    Column("to_lat", Float),
                    Column("to_lon", Float),
                    Column("minutes", Integer),
                    Column("routing_source", String(40)),
                    Column("road_distance_m", Float),
                    Column("travel_time_min", Float),
                    Column("payload", JSON),
                    Column("created", String(40)))
schema_version = Table("schema_version", meta, Column("version", Integer, primary_key=True), Column("applied", String(40)))
SCHEMA = 6


def _ensure_columns(conn):
    """Safely add newly introduced columns to pre-existing SQLite/Postgres tables."""
    insp = inspect(conn)
    additions = {
        "dataset_metadata": [
            ("year", "INTEGER"),
            ("licence", "TEXT"),
            ("published", "VARCHAR(40)"),
            ("data_type", "VARCHAR(30)"),
            ("resolution", "TEXT"),
            ("status", "VARCHAR(30)"),
        ],
        "population_indicators": [
            ("year", "INTEGER"),
            ("source", "TEXT"),
            ("licence", "TEXT"),
            ("published", "VARCHAR(40)"),
            ("data_type", "VARCHAR(30)"),
            ("dataset_key", "VARCHAR(40)"),
            ("area_id", "VARCHAR(100)"),
        ],
    }
    for table_name, cols in additions.items():
        if not insp.has_table(table_name):
            continue
        existing_cols = {c["name"] for c in insp.get_columns(table_name)}
        for col_name, col_type in cols:
            if col_name not in existing_cols:
                conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_type}"))


def seed_reference(conn):
    """Load bundled reference data into queryable tables once per schema version."""
    from datetime import datetime, timezone
    from .config import CONFIG
    from .datasets import REGISTRY, confidence, describe
    from .population import load_extra_epochs
    from .public_data import air_stations, load
    if conn.scalar(select(schema_version.c.version).where(schema_version.c.version == SCHEMA)):
        return
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    for t in (business_categories, dataset_metadata, data_confidence_metrics, population_indicators,
              environmental_observations, flood_observations):
        conn.execute(t.delete())
    for k, c in CONFIG["commercial"]["categories"].items():
        conn.execute(business_categories.insert().values(key=k, name=c["name"], weights=c["weights"],
                     competitors=c.get("competitors", []), complementary=c.get("complementary", [])))
    described = {d["key"]: d for d in describe()}
    for k, m in REGISTRY.items():
        d = described[k]
        year_val = m.get("year") or (int(m["updated"][:4]) if m.get("updated") and m["updated"][:4].isdigit() else None)
        conn.execute(dataset_metadata.insert().values(
            key=k, name=m["name"], source=m["source"], url=m["url"],
            collected=m.get("collected"), updated=m.get("updated"), coverage=m["coverage"],
            resolution=d.get("resolution"), attributes=m["attributes"], limitations=m["limitations"],
            reliability=m["components"]["reliability"],
            year=year_val, licence=d.get("licence"), published=d.get("published"),
            data_type=d.get("data_type"), status=d.get("status")))
        for comp, v in confidence(k, CONFIG["confidence"]["component_weights"])["components"].items():
            conn.execute(data_confidence_metrics.insert().values(dataset=k, component=comp, value=v, computed=now))
    c11 = REGISTRY["census2011"]
    conn.execute(population_indicators.insert(), [
        dict(ward_no=w["ward_no"], name=w["name"], population=w["population"],
             households=w["households"], workers=w["workers"], literate=w["literate"],
             area_km2=w["area_km2"], census_year=2011, year=2011,
             source=c11["source"], licence=c11["licence"], published=c11["published"],
             data_type=c11["data_type"], dataset_key="census2011", area_id=f"bbmp-2011-{w['ward_no']}")
        for w in load("census2011_wards")
    ])
    for ep in load_extra_epochs():
        rows = ep.get("wards") or []
        if not rows:
            continue
        ep_key = ep["dataset_key"]
        if ep_key not in REGISTRY:
            conn.execute(dataset_metadata.insert().values(
                key=ep_key, name=ep.get("name", ep_key), source=ep["source"], url=ep.get("url", ""),
                collected=ep.get("published"), updated=ep.get("published"),
                coverage=ep.get("coverage", "Bengaluru"), attributes="Population by ward",
                limitations=ep.get("limitations", ""), reliability=0.85 if ep["data_type"] == "official_census" else 0.75,
                year=ep["year"], licence=ep["licence"], published=ep.get("published"), data_type=ep["data_type"]))
        conn.execute(population_indicators.insert(), [
            dict(ward_no=w.get("ward_no"), name=w["name"], population=int(round(w["population"])),
                 households=w.get("households"), workers=w.get("workers"), literate=w.get("literate"),
                 area_km2=w.get("area_km2"), census_year=int(ep["year"]), year=int(ep["year"]),
                 source=ep["source"], licence=ep["licence"], published=ep.get("published"),
                 data_type=ep["data_type"], dataset_key=ep_key, area_id=w.get("area_id"))
            for w in rows
        ])
    conn.execute(environmental_observations.insert(), [dict(station=s["name"], agency=s["agency"], lat=s["lat"],
                 lon=s["lon"], metric="AQI", value=s["aqi"], observed=s["observed"], source=REGISTRY["aqi"]["url"])
                 for s in air_stations()])
    conn.execute(flood_observations.insert(), [dict(name=f["name"], record_type=f["record_type"], lat=f["lat"],
                 lon=f["lon"], observed=None, source=REGISTRY["flood"]["url"]) for f in load("flood")])
    conn.execute(schema_version.insert().values(version=SCHEMA, applied=now))


def slug(value):
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")

def init():
    meta.create_all(engine)
    with engine.begin() as conn, (Path(__file__).parent / "catalog.csv").open(newline="", encoding="utf8") as f:
        _ensure_columns(conn)
        existing = set(conn.scalars(select(areas.c.id)))
        for row in csv.DictReader(f):
            key = slug(row["name"])
            if key not in existing:
                conn.execute(areas.insert().values(id=key, **row))
                existing.add(key)
        seed_reference(conn)
        from .public_data import ward_catalog, load
        for row in [*ward_catalog(), *load("places")]:
            if row["id"] not in existing:
                conn.execute(areas.insert().values(**row))
                existing.add(row["id"])


def locality(conn, key):
    row = conn.execute(select(areas).where(areas.c.id == key)).mappings().first()
    return dict(row) if row else None

def nearby(conn, points, lat, lon, radius):
    """Apply an exact radius to Overpass centers on PostGIS, or haversine on SQLite."""
    if engine.dialect.name == "postgresql" and points:
        import json
        ids = conn.execute(text("""
            SELECT p.idx FROM jsonb_to_recordset(CAST(:points AS jsonb))
            AS p(idx integer, lat double precision, lon double precision)
            WHERE ST_DWithin(ST_MakePoint(p.lon,p.lat)::geography,
                             ST_MakePoint(:lon,:lat)::geography,:radius)
        """), dict(points=json.dumps([dict(idx=i, lat=p["lat"], lon=p["lon"])
                                      for i, p in enumerate(points)]), lat=lat, lon=lon, radius=radius))
        return [points[i] for i in ids.scalars()]
    from .analysis import distance
    return [p for p in points if distance(lat, lon, p["lat"], p["lon"]) <= radius]
