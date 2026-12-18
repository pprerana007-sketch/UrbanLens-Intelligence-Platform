"""Dataset registry: provenance, coverage, limitations and confidence components.

Every analytical output names the datasets it used. Confidence components are
documented judgements (0-1) except recency, which is computed from the dataset
date at request time. Edit this file when a dataset is replaced or refreshed.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from pathlib import Path

_PUBLIC_DIR = Path(__file__).with_name("public")
_MODELS_DIR = Path(__file__).with_name("models")
_GHS_AVAILABLE = (_PUBLIC_DIR / "ghs_pop_2025_wards.json.gz").exists() or (_PUBLIC_DIR / "ghs_pop_2025_grid.json.gz").exists()
_ELEVATION_AVAILABLE = (_PUBLIC_DIR / "elevation.json.gz").exists()
_ML_BUNDLE_PATH = _MODELS_DIR / "ml_bundle.joblib"
_ML_AVAILABLE = _ML_BUNDLE_PATH.exists()
_ML_DATE = (
    datetime.fromtimestamp(_ML_BUNDLE_PATH.stat().st_mtime, timezone.utc).date().isoformat()
    if _ML_AVAILABLE
    else None
)

STATUS_LABELS = {
    "active": "Active",
    "historical_baseline": "Historical Baseline",
    "outdated_warning": "Outdated / Undated Warning",
    "unavailable": "Unavailable",
}

REGISTRY = {
    "osm": dict(
        name="OpenStreetMap named places (bundled extract)",
        source="OpenStreetMap contributors via Overpass, ODbL",
        url="https://www.openstreetmap.org/copyright",
        collected="2026-11-12", updated="2026-11-12", published="2026-11-12",
        licence="ODbL 1.0", half_life_days=365,
        coverage="Bengaluru urban bounding box (12.72-13.23 N, 77.38-77.95 E)",
        resolution="Point coordinates (25,694 named POIs across 22 groups)",
        attributes="Name, category (22 groups), coordinates, optional address, phone and opening hours",
        status="active",
        limitations="Crowd-mapped. Only named features are included. Coverage is uneven between core and peripheral areas (e.g. Shopping mall/department-store tags are sparse); one site may appear as several features. Hospital/clinic and supermarket/convenience subtypes are grouped.",
        components=dict(completeness=0.7, reliability=0.75, positional=0.85, coverage=0.8),
        evidence="observation"),
    "places": dict(
        name="OpenStreetMap mapped locality directory (places)",
        source="OpenStreetMap contributors via Overpass, ODbL",
        url="https://www.openstreetmap.org/copyright",
        collected="2026-11-12", updated="2026-11-12", published="2026-11-12",
        licence="ODbL 1.0", half_life_days=365,
        coverage="Bengaluru urban bounding box; 2,097 mapped locality, suburb and PIN records",
        resolution="Point centroids (2,097 named locality nodes)",
        attributes="Locality ID, name, region, coordinates, multilingual & PIN aliases",
        status="active",
        limitations="Crowd-mapped point centroids without parcel or polygon boundaries; used for study-point search and 1.5 km locality briefs.",
        components=dict(completeness=0.8, reliability=0.8, positional=0.85, coverage=0.85),
        evidence="observation"),
    "osm_roads": dict(
        name="OpenStreetMap road geometry (live snapshot)",
        source="OpenStreetMap contributors via Overpass, ODbL",
        url="https://wiki.openstreetmap.org/wiki/Overpass_API",
        collected=None, updated=None, published=None,
        licence="ODbL 1.0", half_life_days=365,
        coverage="Only localities refreshed from OpenStreetMap in this installation (1.5 km around the centre)",
        resolution="Road way segments (1.5 km radius when refreshed)",
        attributes="Road length by class, nearest arterial road",
        status="active",
        limitations="Not bundled offline. Available after 'Refresh from OpenStreetMap' for a locality centre. Grid cells and arbitrary points do not have road metrics.",
        components=dict(completeness=0.8, reliability=0.75, positional=0.9, coverage=0.0),
        evidence="observation"),
    "osm_live": dict(
        name="OpenStreetMap parking, retail, salon, electronics and office tags (live snapshot)",
        source="OpenStreetMap contributors via Overpass, ODbL",
        url="https://wiki.openstreetmap.org/wiki/Overpass_API",
        collected=None, updated=None, published=None,
        licence="ODbL 1.0", half_life_days=365,
        coverage="Only localities refreshed from OpenStreetMap in this installation",
        resolution="Point coordinates (live-only commercial tags when refreshed)",
        attributes="Named parking, clothing, electronics, salon and office features",
        status="active",
        limitations="These tags are not in the bundled extract. Unnamed parking is excluded by the named-feature query.",
        components=dict(completeness=0.5, reliability=0.7, positional=0.85, coverage=0.0),
        evidence="observation"),
    "census2011": dict(
        name="Census of India 2011 ward population (198 BBMP wards)",
        source="Census of India 2011 Primary Census Abstract merged to BBMP ward polygons by S. Sen (github.com/suvajit/opendata), CC BY-SA 3.0",
        url="https://github.com/suvajit/opendata/tree/master/BBMP/data",
        collected="2011-03-01", updated="2011-03-01", published="2011-03-01",
        year=2011, licence="CC BY-SA 3.0", data_type="official_census",
        provenance_label="Census 2011 (Historical Official Baseline)",
        half_life_days=3650,
        coverage="BBMP 2011 limits (198 wards, ~712 km²). Areas outside are unavailable, not zero.",
        resolution="Ward polygons (198 BBMP wards; ~3.6 km² mean ward area)",
        attributes="Population, households, workers, literate persons, ward area",
        status="historical_baseline",
        limitations="Fifteen years old (2011 baseline); fast-growing peripheral wards have changed substantially. Retained strictly for literacy rate and 2011 worker-participation scaling where coverage >=50%.",
        components=dict(completeness=0.95, reliability=0.95, positional=0.7, coverage=0.85),
        evidence="observation"),
    "ghs_pop_2025": dict(
        name="Copernicus GHS-POP 2025 (100 m, Gridded Estimate — R2023A)",
        source="European Commission JRC / Copernicus GHSL (GHS-POP E2025 R2023A, 100 m), clipped to Bengaluru and aggregated to 369 GBA wards",
        url="https://human-settlement.emergency.copernicus.eu/ghs_pop2023.php",
        collected="2023-05-01", updated="2023-05-01", published="2023-05-01",
        year=2025, licence="CC BY 4.0", data_type="gridded_estimate",
        provenance_label="Copernicus GHS-POP 2025 (100 m, Gridded Estimate — R2023A)",
        half_life_days=1825,
        coverage="Bengaluru 100 m gridded raster and all 369 GBA wards (~13.4M inside GBA)",
        resolution="100 m gridded raster (~0.01 km² cells; aggregated to 369 GBA wards & 714 1 km grid cells)",
        attributes="100 m residential population grid totals, 369 GBA ward populations and densities",
        status="active" if _GHS_AVAILABLE else "unavailable",
        limitations="Modelled top-down dasymetric gridded population estimate (R2023A) allocating census projections onto satellite-detected built-up volume (GHS-BUILT-S). Local built-up allocation can over- or under-estimate blocks where commercial floorspace, high-rise occupancy, or recent construction diverge from the model; does not replace an official decennial census for literacy or worker counts.",
        components=dict(completeness=0.95, reliability=0.8, positional=0.85, coverage=0.95) if _GHS_AVAILABLE else dict(completeness=0.0, reliability=0.0, positional=0.0, coverage=0.0),
        evidence="model_prediction" if _GHS_AVAILABLE else "unavailable",
        available=_GHS_AVAILABLE),
    "elevation": dict(
        name="Copernicus GLO-30 Digital Elevation Model (30 m)",
        source="Copernicus DEM GLO-30 (1 arcsec / ~30 m, European Space Agency / Sinergise open licence)",
        url="https://dataspace.copernicus.eu/explore-data/data-collections/copernicus-contributing-missions/collections-description/COP-DEM",
        collected="2021-01-01", updated="2021-01-01", published="2021-01-01",
        year=2021, licence="Copernicus DEM Open Licence", data_type="terrain_dem",
        provenance_label="Copernicus GLO-30 DEM (30 m)",
        half_life_days=3650,
        coverage="All 714 Bengaluru 1 km grid cells (EPSG:32643)",
        resolution="30 m native DEM summarized to 1 km UTM grid cells (714 cells)",
        attributes="Mean elevation (m), minimum elevation (m), mean slope (degrees), relative elevation vs 3x3 neighbours (m)",
        status="active" if _ELEVATION_AVAILABLE else "unavailable",
        limitations="1 km cell summary of 30 m surface elevation; does not model sub-cell micro-topography, storm-drain capacity, or rainfall intensity.",
        components=dict(completeness=0.98, reliability=0.95, positional=0.9, coverage=1.0) if _ELEVATION_AVAILABLE else dict(completeness=0.0, reliability=0.0, positional=0.0, coverage=0.0),
        evidence="observation" if _ELEVATION_AVAILABLE else "unavailable",
        available=_ELEVATION_AVAILABLE),
    "flood": dict(
        name="Published flood, flood-prone and low-lying points",
        source="BBMP / KSRSAC via OpenCity; coordinates compiled by Neer Vazhvu",
        url="https://data.opencity.in/dataset/flooding-locations-in-bengaluru-urban",
        collected=None, updated=None, published="Undated",
        licence="Public civic open data (BBMP / KSRSAC via OpenCity)", half_life_days=1825,
        coverage="BBMP area; 398 point records",
        resolution="Point coordinates (398 undated locality/vulnerability points)",
        attributes="Name, record type (vulnerable point, flood-prone locality, low-lying area), coordinates",
        status="outdated_warning",
        limitations="Undated snapshot without flood depth, frequency, duration or spatial extent. A locality name is represented by one point. Absence of a record is not evidence of safety.",
        components=dict(completeness=0.6, reliability=0.8, positional=0.6, coverage=0.75),
        evidence="historical_observation"),
    "drains": dict(
        name="Primary and secondary storm-water drains",
        source="KSRSAC via OpenCity and Neer Vazhvu",
        url="https://www.neervazhvu.org/bangalore/flood-risk",
        collected=None, updated=None, published="Undated",
        licence="Public civic open data (KSRSAC via OpenCity)", half_life_days=1825,
        coverage="BBMP area; 1,033 simplified line segments",
        resolution="Simplified polylines (1,033 primary/secondary drain segments)",
        attributes="Drain class and simplified geometry",
        status="outdated_warning",
        limitations="Undated snapshot simplified for display; no channel capacity, silt/condition, or tertiary drains. Buffer screening uses 50 m (primary) and 35 m (secondary) and is not a legal survey.",
        components=dict(completeness=0.6, reliability=0.75, positional=0.6, coverage=0.75),
        evidence="observation"),
    "water": dict(
        name="BWSSB water supply lines (simplified subset)",
        source="BWSSB maps via OpenCity, public domain; converted by the water-stress dashboard project",
        url="https://data.opencity.in/dataset/bwssb-water-supply-lines-map-of-bengaluru",
        collected=None, updated="2024-01-01", published="2024-01-01",
        licence="Public domain", half_life_days=1825,
        coverage="Core BWSSB service area; 6,926 simplified line segments",
        resolution="Simplified polylines (6,926 supply-line segments)",
        attributes="Line geometry only",
        status="active",
        limitations="Mapped proximity does not establish household connection eligibility, supply hours, pressure, or groundwater availability. Actual service requires BWSSB and site confirmation.",
        components=dict(completeness=0.55, reliability=0.7, positional=0.6, coverage=0.65),
        evidence="observation"),
    "aqi": dict(
        name="CPCB / KSPCB air-quality station readings",
        source="Bengaluru Smart City public AQI feed",
        url="https://www.opendata.benscl.com/wss/getaqidata.htm",
        collected="2026-11-09", updated="2026-11-09", published="2026-11-09",
        licence="Public civic open data (CPCB / KSPCB / Bengaluru Smart City)", half_life_days=30,
        coverage="11 monitoring stations; values apply at the station and timestamp",
        resolution="11 point stations (nearest-station screening within 8 km)",
        attributes="Station, agency, AQI, observation time",
        status="outdated_warning",
        limitations="Single snapshot per station (6-9 Nov 2026), not an annual mean or live feed. Interpolating to a location is approximate; confidence falls with station distance.",
        components=dict(completeness=0.4, reliability=0.9, positional=0.5, coverage=0.5),
        evidence="historical_observation"),
    "wards": dict(
        name="GBA ward boundaries (2025 delimitation)",
        source="GBA ward lookup and Civic Data Commons boundary layer",
        url="https://data.kaun.city/bengaluru/wards/",
        collected="2025-01-01", updated="2025-01-01", published="2025-01-01",
        licence="Public civic open data (GBA / Civic Data Commons)", half_life_days=3650,
        coverage="369 wards across five corporations",
        resolution="Ward polygons (369 GBA wards; 2025 delimitation)",
        attributes="Ward name, number, corporation, simplified polygon",
        status="active",
        limitations="Simplified for display and point-in-polygon screening.",
        components=dict(completeness=0.95, reliability=0.9, positional=0.8, coverage=0.95),
        evidence="observation"),
    "ml_bundle": dict(
        name="UrbanLens ML Intelligence Bundle (5 models + SHAP)",
        source="Trained locally via scripts/train_ml.py from bundled grid, OSM, GHS-POP 2025, Copernicus GLO-30 DEM, and BBMP/KSRSAC layers",
        url="/api/ml/summary",
        collected=_ML_DATE, updated=_ML_DATE, published=_ML_DATE,
        licence="Derived from open datasets (CC BY 4.0 / ODbL / Copernicus / OpenCity)", half_life_days=365,
        coverage="All 714 Bengaluru 1 km grid cells (point queries snap to nearest centroid)",
        resolution="1 km UTM grid (714 cells; 49 unsupervised + Spatial Block CV supervised features)",
        attributes="PCA+KMeans (k=4), IsolationForest outliers, Cosine NearestNeighbors, XGBoost Flood Susceptibility + SHAP, LightGBM Commercial Market-Gap (9 targets across 12 categories) + SHAP",
        status="active" if _ML_AVAILABLE else "unavailable",
        limitations="Exploratory archetypes and static Spatial Block CV susceptibility/market-gap indicators; never alters deterministic RSS/CSS scores, does not forecast real-time floods, and never predicts commercial revenue or profit.",
        components=dict(completeness=0.9, reliability=0.8, positional=0.8, coverage=1.0) if _ML_AVAILABLE else dict(completeness=0.0, reliability=0.0, positional=0.0, coverage=0.0),
        evidence="model_prediction" if _ML_AVAILABLE else "unavailable",
        available=_ML_AVAILABLE),
    "heat": dict(
        name="Urban heat (land surface temperature)",
        source="Not bundled. Integration point: urbanlens/public/heat.json.gz with cell-level LST from Landsat 8/9 or MODIS.",
        url="https://www.usgs.gov/landsat-missions/landsat-collection-2-level-2-science-products",
        collected=None, updated=None, published=None,
        licence="Not bundled (USGS Landsat 8/9 or NASA MODIS open data when integrated)", half_life_days=365,
        coverage="Unavailable (0 of 714 cells)",
        resolution="Target: 30 m-1 km Landsat 8/9 or MODIS LST",
        attributes="Land surface temperature by grid cell",
        status="unavailable",
        limitations="Not available in this installation (Landsat/MODIS LST raster not bundled). Heat exposure is always reported as unavailable and never estimated.",
        components=dict(completeness=0.0, reliability=0.0, positional=0.0, coverage=0.0),
        evidence="unavailable", available=False),
}

EVIDENCE_TYPES = {
    "proximity_screening": "Proximity-based screening",
    "historical_observation": "Historical observation",
    "model_prediction": "Model-based prediction",
    "validated_forecast": "Validated forecast",
    "observation": "Mapped observation",
    "unavailable": "Unavailable",
}


def recency(key: str, today: date | None = None) -> float:
    meta = REGISTRY[key]
    stamp = meta.get("updated")
    if not stamp:
        return 0.5
    today = today or datetime.now(timezone.utc).date()
    age = max(0, (today - date.fromisoformat(stamp[:10])).days)
    return round(0.5 ** (age / meta["half_life_days"]), 3)


def confidence(key: str, weights: dict, overrides: dict | None = None, today: date | None = None) -> dict:
    """Return component scores (0-1) and a 0-10 dataset confidence."""
    meta = REGISTRY[key]
    comp = dict(meta["components"], recency=recency(key, today))
    if overrides:
        comp.update(overrides)
    total = sum(weights.values())
    value = sum(comp[k] * w for k, w in weights.items()) / total
    return dict(components={k: round(v, 3) for k, v in comp.items()}, score=round(10 * value, 1))


def describe(today: date | None = None):
    from .config import CONFIG
    weights = CONFIG["confidence"]["component_weights"]
    out = []
    for key, meta in REGISTRY.items():
        row = {k: v for k, v in meta.items() if k != "components"}
        row["key"] = key
        row.setdefault("year", int(meta["updated"][:4]) if meta.get("updated") and meta["updated"][:4].isdigit() else None)
        row.setdefault("licence", "ODbL" if "ODbL" in meta["source"] else ("Public domain" if "public domain" in meta["source"].lower() else "See source"))
        row.setdefault("published", meta.get("updated"))
        row.setdefault("resolution", meta.get("coverage"))
        row.setdefault("data_type", meta.get("evidence"))
        row["evidence_label"] = EVIDENCE_TYPES[meta["evidence"]]
        conf = confidence(key, weights, today=today)
        row["confidence"] = conf
        row["available"] = meta.get("available", True)
        status = meta.get("status")
        if not row["available"]:
            status = "unavailable"
        elif status is None:
            status = "outdated_warning" if conf["components"]["recency"] < 0.5 else "active"
        elif status == "active" and meta.get("updated") and conf["components"]["recency"] < 0.5:
            status = "outdated_warning"
        row["status"] = status
        row["status_label"] = STATUS_LABELS.get(status, status)
        out.append(row)
    return out
