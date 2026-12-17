# UrbanLens: Complete Technical Reference for Academic Publication

**Platform Version:** `3.0.0` · **Scoring Config Version:** `2026.12-1` · **Database Schema Version:** `6`  
**Study Domain:** Bengaluru, Karnataka, India (Bounding Box: `12.72°–13.23° N`, `77.38°–77.95° E`; 369 Greater Bengaluru Authority [GBA] wards across 5 city corporations)  
**Spatial Reference:** WGS 84 / UTM Zone 43N (`EPSG:32643`) for metric computation; WGS 84 (`EPSG:4326`) for I/O and map rendering.

---

## 1. System Architecture & Pipeline Overview

UrbanLens is a local-first urban spatial decision intelligence system combining deterministic, transparent multi-criteria indexing with exploratory unsupervised learning, Spatial Block Cross-Validated supervised gradient boosting, TreeSHAP attribution, road-network accessibility routing, and fact-grounded analytical summarization.

### 1.1 End-to-End Processing Pipeline

1. **Data Ingestion & Layer Construction (`urbanlens/public_data.py`, `scripts/`)**
   - **Bundled Static Civic & OSM Extracts (`urbanlens/public/`):** OpenStreetMap named places (`facilities.json.gz`, 25,694 POIs) and locality centroids (`places.json.gz`, 2,097 nodes), GBA 2025 ward polygons (`wards.json.gz`, 369 wards), Census of India 2011 ward boundaries and Primary Census Abstract attributes (`census2011_wards.json.gz`, 198 BBMP wards), BBMP/KSRSAC historical flood points (`flood.json.gz`, 398 records), KSRSAC storm-water drains (`drains.json.gz`, 1,033 segments), BWSSB water supply lines (`water.json.gz`, 6,926 segments), and CPCB/KSPCB air-quality station readings (`aqi.csv`, 11 stations).
   - **Offline GeoTIFF Raster Ingestion Pipelines:**
     - `scripts/build_population_layer.py` clips Copernicus GHS-POP E2025 R2023A (100 m) GeoTIFF rasters to Bengaluru (`12.72–13.23° N`, `77.38–77.95° E`), aggregates pixels to all 369 GBA ward polygons (`ghs_pop_2025_wards.json.gz`), emits the compact 618 × 690 raster grid (`ghs_pop_2025_grid.json.gz`), records epoch provenance (`population_epochs.json.gz`), and synchronizes `population_indicators` and `dataset_metadata` in SQLite/PostgreSQL.
     - `scripts/build_elevation_layer.py` ingests Copernicus DEM GLO-30 (30 m) GeoTIFF data via `rasterio`, computes pixel-level terrain slope in degrees with latitude-adjusted metre spacing, and aggregates cell-level terrain statistics across all 714 Bengaluru 1 km grid cells (`elevation.json.gz`).
   - **On-Demand Live Enrichment (`urbanlens/analysis.py`, `urbanlens/geocode.py`):** Explicit user-triggered Overpass API queries refresh 1.5 km locality snapshots (capturing road density, nearest arterial vertex distance, and 5 live-only commercial categories), while Nominatim handles bounded forward/reverse geocoding with a 1.1 s rate limiter and 30-day disk cache.

2. **`EPSG:32643` Projection & Feature Extraction (`urbanlens/geo.py`, `urbanlens/features.py`, `urbanlens/grid.py`, `urbanlens/population.py`)**
   - Every WGS 84 coordinate is projected into `EPSG:32643` using a zero-dependency Karney (2011) 3rd-order Krüger series implementation (`to_utm` / `from_utm`).
   - `point_features(lat, lon, live)` extracts **165 raw feature keys** per location (augmented to **168** on 1 km grid cells with square-footprint `cell.*` metrics) across multi-radius POI counts (`300`, `500`, `1,000`, `1,500` m), nearest-facility distances (up to `8,000` m), flood distance-decay exposure, storm-drain buffer classes, BWSSB pipeline distances, Copernicus GLO-30 terrain metrics, nearest AQI station readings (within `8,000` m), areal-weighted Copernicus GHS-POP 2025 catches, Census 2011 literacy/worker ratios, and matched-footprint `2011 → 2025` population growth rates.
   - `grid.cells()` tessellates GBA ward boundaries into **714** aligned `1,000 m × 1,000 m` UTM cells (`i ∈ [767, 800]`, `j ∈ [1420, 1453]`), computing centroid point features plus exact square-cell population and growth statistics, cached in `data/grid-1000-<sha256_12>.json.gz`.

3. **Dual Analytical Engines: Deterministic Core + Isolated ML Layer**
   - **Deterministic Engine (`scoring.py`, `risk.py`, `confidence.py`, `assessment.py`, `scenarios.py`, `intel.py`):** Computes 0–10 Residential Suitability Scores (RSS) across 8 parameters and Commercial Suitability Scores (CSS) across 12 business categories, enforces missing-data non-imputation (`None` stays `None` and triggers parameter weight renormalization), applies hard risk caps (`4.0`, `6.0`, `8.5`) from primary flood/waterlogging/drainage screening, computes a separate 5-factor Data Confidence Score, evaluates ±10% weight-perturbation sensitivity, runs What-If counterfactual feature simulations, and ranks grid cells via the Smart Site Selector.
   - **Machine Learning Layer (`scripts/train_ml.py`, `urbanlens/ml.py`):** Trains and persists (`urbanlens/models/ml_bundle.joblib`, `ml_metrics.json`) **3 unsupervised models** (`PCA + KMeans`, `IsolationForest`, cosine `NearestNeighbors` over 49 standardized indicators) and **2 supervised Spatial Block CV models** with `TreeExplainer` SHAP attributions (`XGBClassifier` for static Flood Susceptibility across 11 terrain/drain/urbanization features; `LGBMRegressor` for Commercial Market-Gap across 4 retail/service categories). **Architectural separation invariant:** ML outputs are strictly exploratory/diagnostic and never alter deterministic RSS/CSS weights, deterministic risk caps, or Data Confidence scores.

4. **FastAPI REST Layer, Persistence, Valhalla Routing & Grounded AI**
   - **FastAPI Backend (`app.py`, `urbanlens/routes.py`):** Exposes **54 unique API path templates** (**57 HTTP endpoint operations**) plus static SPA serving (`/`, `/assets`).
   - **Database Layer (`urbanlens/db.py`):** SQLAlchemy 2.x Core targeting local SQLite (`data/urbanlens.sqlite3`) by default or optional PostgreSQL/PostGIS (`DATABASE_URL`, `postgis/postgis:16-3.4` in `compose.yaml` using `ST_DWithin` on `geography` types).
   - **Valhalla Routing (`urbanlens/routing.py`, `urbanlens/catchment.py`):** Computes `walk`, `drive`, and `bicycle` road-network routes, multi-facility access paths, and 5–30 min isochrones with persistent SQLite caching (`route_cache`) and strict offline straight-line fallback contracts.
   - **UrbanLens AI (`urbanlens/assistant.py`) & Buyer Due Diligence (`urbanlens/buyer.py`):** Parses natural-language questions, builds a JSON `facts` payload directly from all deterministic, demographic, ML, and routing engines, generates deterministic offline template responses or LLM-rephrased answers guarded by strict numeric token verification (`grounded()`), and serves a read-only statutory portal due-diligence checklist.

5. **Presentation & Export Layer (`frontend/`, `urbanlens/reports.py`, `urbanlens/pdf.py`)**
   - **SPA Frontend:** React 19 + TypeScript 5.9 + Leaflet 1.9.4 + Recharts 3.11.3 bundled via Vite 7.3.8 into `frontend/dist/`. Includes Overview Dashboard, Explore Bengaluru, Residential/Commercial Intelligence, Risk Intelligence, What-If Simulator, Business Opportunity Finder, Grid Intelligence, Smart Site Selector, ML Intelligence, Location Comparison, UrbanLens AI, Saved Locations, and Reports & Analytics (Data Health & Provenance Dashboard).
   - **Exports:** ReportLab A4 PDF briefs (`assessment_pdf`, `comparison_pdf`, `opportunity_pdf`, `grid_pdf`, `scenario_pdf`, and legacy `make_pdf` with embedded `NotoSansKannada.ttf` Unicode support) and formula-injection-guarded UTF-8 BOM CSV exports (`rows_csv`, `/api/areas/{key}/facilities.csv`, `/api/grid-intelligence/cells.csv`, `/api/comparison/export.csv`).

### 1.2 API Endpoint Inventory (54 Path Templates / 57 Operations)

| Group | Method(s) & Endpoint Paths | Purpose |
|---|---|---|
| **Health & Configuration** | `GET /api/health`, `GET /api/config/scoring`, `GET /api/overview` | DB/ML/dataset readiness (`schema_version=6`, `scoring_version=2026.12-1`), full scoring spec, city-wide 714-cell summary |
| **Catalog, Geocode & Legacy Brief** | `GET /api/areas`, `POST /api/areas`, `GET /api/areas/{key}`, `POST /api/areas/{key}/refresh`, `GET /api/lookup`, `GET /api/near-address`, `GET /api/compare`, `GET /api/insights`, `POST /api/areas/{key}/issues`, `GET /api/areas/{key}/facilities.csv`, `GET /api/areas/{key}/report.pdf` | 2,495+ locality/ward search, Nominatim search/reverse lookup, live Overpass refresh, crowdsourced issue reports, legacy Buyer Brief PDF/CSV |
| **Assessments, Risk & Due Diligence** | `GET /api/residential/assess`, `GET /api/residential/report.pdf`, `GET /api/commercial/categories`, `GET /api/commercial/assess`, `GET /api/commercial/report.pdf`, `GET /api/risk-analysis`, `GET /api/due-diligence/checklist` | 0–10 RSS/CSS scoring with ±10% sensitivity & confidence, risk screening & caps, water honesty payload, 5-portal Karnataka legal checklist, PDF export |
| **Valhalla Routing & Catchments** | `GET /api/routing/route`, `GET /api/routing/nearest-access`, `GET /api/routing/isochrones`, `GET /api/catchment` | Point-to-point road routes, parallel 6-facility access routing, 5–30 min isochrones (`walk`/`drive`/`bicycle`), catchment demographics |
| **Grid, Opportunity & Site Discovery** | `GET /api/business-opportunities`, `GET /api/business-opportunities/report.pdf`, `GET /api/grid-intelligence/layer`, `GET /api/grid-intelligence/cell/{cell_id}`, `GET /api/grid-intelligence/best`, `GET /api/grid-intelligence/report.pdf`, `GET /api/grid-intelligence/cells.csv`, `POST /api/recommendations` | 12-category opportunity ranking (≥70% coverage), 11 grid heatmap layers across 714 cells, cell detail with 3×3 Moore neighbours, Smart Site Selector (≥2 km spacing) |
| **Simulation & Comparison** | `POST /api/scenarios/simulate`, `POST /api/scenarios/report.pdf`, `GET /api/scenarios/saved`, `POST /api/comparison`, `POST /api/comparison/report.pdf`, `POST /api/comparison/export.csv` | Counterfactual feature-level What-If simulator (12 scenario types), 2–5 site multi-mode comparison, PDF/CSV exports |
| **ML Intelligence** | `GET /api/ml/summary`, `GET /api/ml/cells`, `GET /api/ml/cell/{cell_id}`, `GET /api/ml/point`, `GET /api/ml/flood-susceptibility`, `GET /api/ml/commercial-gap` | Unsupervised archetypes/outliers/cosine peers, XGBoost Flood Susceptibility + SHAP, LightGBM Market-Gap + SHAP |
| **UrbanLens AI** | `POST /api/ai-assistant/chat`, `GET /api/ai-assistant/status` | Intent/entity parsing, multi-engine JSON fact grounding, template or guard-verified LLM replies |
| **Data Health, Trends & Accounts** | `GET /api/data-quality/datasets`, `GET /api/data-quality`, `GET /api/trends`, `GET/POST /api/saved-locations`, `PUT/DELETE /api/saved-locations/{rid}`, `POST /api/account/{action}`, `GET /api/account`, `POST /api/logout` | 14-dataset provenance registry, AQI/OSM/population epoch trends, scrypt-hashed account sessions, saved shortlist CRUD |

### 1.3 Database Schema (`SCHEMA = 6`)

All 28 tables defined in `urbanlens/db.py` are created via SQLAlchemy `MetaData.create_all()` with non-destructive column migration (`_ensure_columns`) and version-gated seeding (`schema_version.version == 6`):

- **Core & Locality Workspace Tables (6):** `localities`, `osm_snapshots`, `accounts` (salted `Scrypt` hashes, `n=2^14, r=8, p=1`), `sessions` (SHA-256 token hashes), `urban_problem_reports`, `locality_comparisons`.
- **Separately Sourced Evidence Tables (6):** `locality_boundaries`, `infrastructure`, `environment`, `historical_flood_records`, `official_problem_records`, `risk_predictions` (empty unless separately sourced external evidence is loaded).
- **Intelligence Platform Tables (16):**
  - `saved_locations` (`id`, `owner`, `name`, `lat`, `lon`, `kind`, `category`, `notes`, `created`, `updated`)
  - `user_preferences` (`owner`, `payload`, `updated`)
  - `assessments` (`id`, `kind`, `category`, `lat`, `lon`, `name`, `score`, `risk_adjusted`, `confidence`, `coverage`, `config_version`, `created`)
  - `assessment_factors` (`id`, `assessment` FK, `parameter`, `weight`, `score`, `contribution`, `coverage`)
  - `simulation_scenarios` (`id`, `owner`, `name`, `lat`, `lon`, `kind`, `category`, `scenarios`, `original`, `simulated`, `created`)
  - `recommendation_results` (`id`, `kind`, `category`, `weights`, `results`, `created`)
  - `grid_cells` (`id`, `lat`, `lon`, `ward`, `bounds`, `residential`, `population`, `flood`, `cell_m`)
  - `business_categories` (`key`, `name`, `weights`, `competitors`, `complementary`)
  - `dataset_metadata` (`key`, `name`, `source`, `url`, `collected`, `updated`, `coverage`, `resolution`, `attributes`, `limitations`, `reliability`, `year`, `licence`, `published`, `data_type`, `status`)
  - `data_confidence_metrics` (`id`, `dataset` FK, `component`, `value`, `computed`)
  - `population_indicators` (`id`, `ward_no`, `name`, `population`, `households`, `workers`, `literate`, `area_km2`, `census_year`, `year`, `source`, `licence`, `published`, `data_type`, `dataset_key`, `area_id`)
  - `environmental_observations` (`id`, `station`, `agency`, `lat`, `lon`, `metric`, `value`, `observed`, `source`)
  - `flood_observations` (`id`, `name`, `record_type`, `lat`, `lon`, `observed`, `source`)
  - `snapshot_history` (`id`, `area` FK, `updated`, `source_date`, `counts`, `road_km`)
  - `route_cache` (`cache_key`, `kind`, `mode`, `from_lat`, `from_lon`, `to_lat`, `to_lon`, `minutes`, `routing_source`, `road_distance_m`, `travel_time_min`, `payload`, `created`)
  - `schema_version` (`version`, `applied`)

---

## 2. Datasets & Provenance (Full Table)

UrbanLens tracks **14 datasets** in `urbanlens/datasets.py` (`REGISTRY`). Recency is computed dynamically at request time using `0.5 ** (age_days / half_life_days)` (or `0.5` when undated), evaluated below against `2026-12-17`.

| Key | Dataset Name | Source | Published / Snapshot Date | Licence | Record Count & Coverage | Spatial Resolution | Status | Known Limitations |
|---|---|---|---|---|---|---|---|---|
| `osm` | OpenStreetMap named places (bundled extract) | OpenStreetMap contributors via Overpass | `2026-11-12` (`2026-11-12T13:13:27Z`) | `ODbL 1.0` | **25,694** named POIs across 22 groups; Bengaluru bbox (`12.72–13.23° N, 77.38–77.95° E`) | Point coordinates | `active` (Conf: **8.0/10**) | Crowd-mapped; named features only; uneven core vs. periphery coverage (`Shopping` mall/department-store tags sparse: 172 records); hospital/clinic and supermarket/convenience subtypes grouped |
| `places` | OpenStreetMap mapped locality directory | OpenStreetMap contributors via Overpass | `2026-11-12` | `ODbL 1.0` | **2,097** locality, suburb, and PIN centroids; Bengaluru bbox | Point centroids | `active` (Conf: **8.4/10**) | Point centroids without parcel or polygon extents; used for study-point search and 1.5 km locality briefs |
| `osm_roads` | OpenStreetMap road geometry (live snapshot) | OpenStreetMap contributors via Overpass API | Live on refresh (`None` bundled) | `ODbL 1.0` | Only localities refreshed in installation (1.5 km radius around centre) | Road way segments (`motorway`–`service`) | `active` (Conf: **5.8/10** baseline, `coverage=0.0` until refreshed) | Not bundled offline; available only after `Refresh from OpenStreetMap`; arterial distance is measured to nearest way vertex |
| `osm_live` | OpenStreetMap parking, retail, salon, electronics & office tags | OpenStreetMap contributors via Overpass API | Live on refresh (`None` bundled) | `ODbL 1.0` | Only localities refreshed in installation (1.5 km radius) | Point coordinates (5 live-only commercial groups) | `active` (Conf: **5.0/10** baseline, `coverage=0.0` until refreshed) | Not in bundled extract; unnamed parking excluded by `["name"]` Overpass selector |
| `wards` | GBA ward boundaries (2025 delimitation) | Greater Bengaluru Authority (GBA) & Civic Data Commons (`data.kaun.city`) | `2025-01-01` | Public civic open data (GBA / Civic Data Commons) | **369** wards across 5 corporations (`West: 112`, `North: 72`, `South: 72`, `Central: 63`, `East: 50`) | Simplified ward polygons | `active` (Conf: **9.0/10**) | Simplified polygon geometry for display and point-in-polygon screening |
| `census2011` | Census of India 2011 ward population | Census of India 2011 PCA merged to BBMP polygons by S. Sen (`suvajit/opendata`) | `2011-03-01` | `CC BY-SA 3.0` | **198** BBMP wards; **8,443,675** pop, **3,692,394** workers, **2,101,831** households, **6,677,194** literate; **711.59 km²** UTM area | Ward polygons (~3.6 km² mean ward area) | `historical_baseline` (Conf: **7.7/10**, `recency=0.334`) | 15 years old (`half_life=3,650 d`); retained strictly for `pop.literacy` and 2011 worker/household ratios where coverage ≥50%; areas outside BBMP 2011 are `None` (unavailable) |
| `ghs_pop_2025` | Copernicus GHS-POP 2025 (100 m, Gridded Estimate — R2023A) | European Commission JRC / Copernicus GHSL (`GHS-POP E2025 R2023A`) | `2023-05-01` (epoch `2025`) | `CC BY 4.0` | **13,405,121** residents across **369** GBA wards (**717.19 km²**); **618 × 690** raster pixels over Bengaluru bbox | 100 m gridded raster (~`0.0008256°` / ~90 m cell); aggregated to 369 wards & 714 1 km cells | `active` (Conf: **8.3/10**, `recency=0.604`) | **Top-down dasymetric allocation caveat:** allocates census projections onto satellite-detected built-up volume (`GHS-BUILT-S`); local allocation can over- or under-estimate commercial districts, high-rise occupancy, or recent construction; does not replace an official decennial census for literacy or worker counts |
| `elevation` | Copernicus GLO-30 Digital Elevation Model (30 m) | European Space Agency / Sinergise (`COP-DEM GLO-30`) | `2021-01-01` | Copernicus DEM Open Licence | **714 / 714** Bengaluru 1 km grid cells (`1,056–1,107` DEM pixels/cell; mean `1,078.5`) | 30 m native (1 arcsec: `dx=30.1327 m`, `dy=30.9222 m`) summarized to 1 km UTM grid | `active` (Conf: **9.0/10**, `recency=0.662`) | 1 km cell summary (`elevation_m`, `elevation_min_m`, `slope_deg`, `relative_elevation_m`); omits sub-cell micro-topography, drain capacity, and rainfall |
| `flood` | Published flood, flood-prone & low-lying points | BBMP / KSRSAC via OpenCity; coordinates by Neer Vazhvu | `Undated` (`None`) | Public civic open data (BBMP / KSRSAC via OpenCity) | **398** points (`200` `vulnerable_unnamed`, `128` `named_low_lying`, `70` `named_flood_prone`); BBMP area | Point coordinates | `outdated_warning` (Conf: **6.6/10**, `recency=0.500`) | Undated snapshot without flood depth, frequency, duration, or extent; one point per locality name; absence of a record is not evidence of safety |
| `drains` | Primary & secondary storm-water drains | KSRSAC via OpenCity and Neer Vazhvu | `Undated` (`None`) | Public civic open data (KSRSAC via OpenCity) | **1,033** segments (`163` primary, `870` secondary); BBMP area | Simplified polylines | `outdated_warning` (Conf: **6.5/10**, `recency=0.500`) | Undated simplified polylines; excludes channel hydraulic capacity, siltation/condition, and tertiary drains; 50 m / 35 m buffers are screening indicators, not legal surveys |
| `water` | BWSSB water supply lines (simplified subset) | BWSSB maps via OpenCity; converted by water-stress dashboard project | `2024-01-01` | Public domain | **6,926** line segments; core BWSSB service area | Simplified polylines | `active` (Conf: **6.4/10**, `recency=0.663`) | Mapped proximity does not establish household connection eligibility, Cauvery supply schedule, pressure, or borewell/groundwater status |
| `aqi` | CPCB / KSPCB air-quality station readings | Bengaluru Smart City public AQI feed (`opendata.benscl.com`) | `2026-11-09` (readings `2026-11-06` to `2026-11-09`) | Public civic open data (CPCB / KSPCB / Smart City) | **11** stations (AQI `60–125`, mean `97.73`); nearest-station match within `8,000` m | 11 point stations | `outdated_warning` (Conf: **5.6/10**, `recency=0.416`, `half_life=30 d`) | Single snapshot per station (`6–9 Nov 2026`), not an annual mean or live stream; nearest-station interpolation degrades with distance |
| `ml_bundle` | UrbanLens ML Intelligence Bundle (5 models + SHAP) | Locally trained via `scripts/train_ml.py` from bundled layers | Build date (`2026-12-17`) | Derived from open datasets (`CC BY 4.0` / `ODbL` / Copernicus / OpenCity) | **714** Bengaluru 1 km grid cells | 1 km UTM grid (49 unsupervised + Spatial Block CV supervised features) | `active` (Conf: **9.0/10**, `recency=1.000`) | Exploratory archetypes & static Spatial Block CV indicators only; never alters RSS/CSS scores, does not forecast real-time floods, and never predicts commercial revenue |
| `heat` | Urban heat (land surface temperature) | Not bundled (integration point: `urbanlens/public/heat.json.gz` from USGS Landsat 8/9 or NASA MODIS) | `None` | Not bundled (USGS Landsat 8/9 or NASA MODIS when integrated) | Unavailable (**0 of 714** cells) | Target: 30 m–1 km LST | `unavailable` (Conf: **1.0/10** baseline, `available=False`) | Not available in this installation; heat exposure is always reported as `unavailable` and never estimated |

### 2.1 Bundled Repository Artifact Sizes & OSM Category Counts

All compressed public datasets and pre-trained ML artifacts tracked in Git are compact and well below standard repository size thresholds:

- **ML Artifacts (`urbanlens/models/`):**
  - `ml_bundle.joblib`: `1,354,912` bytes (`1,323.16 KiB` / `1.2921 MiB`)
  - `ml_metrics.json`: `18,208` bytes (`17.78 KiB` / `0.0174 MiB`)
- **Public Layer Artifacts (`urbanlens/public/`):**
  - `facilities.json.gz`: `759,263` bytes (`741.47 KiB`)
  - `ghs_pop_2025_grid.json.gz`: `610,252` bytes (`595.95 KiB`)
  - `census2011_wards.json.gz`: `235,065` bytes (`229.56 KiB`)
  - `wards.json.gz`: `187,732` bytes (`183.33 KiB`)
  - `water.json.gz`: `110,280` bytes (`107.70 KiB`)
  - `drains.json.gz`: `106,558` bytes (`104.06 KiB`)
  - `places.json.gz`: `66,710` bytes (`65.15 KiB`)
  - `elevation.json.gz`: `16,907` bytes (`16.51 KiB`)
  - `population_epochs.json.gz`: `11,928` bytes (`11.65 KiB`)
  - `ghs_pop_2025_wards.json.gz`: `10,880` bytes (`10.62 KiB`)
  - `flood.json.gz`: `9,811` bytes (`9.58 KiB`)
  - `aqi.csv`: `655` bytes (`0.64 KiB`)
  - `facility_metadata.json.gz`: `175` bytes (`0.17 KiB`)
- **Bundled OSM Named POI Breakdown (`25,694` records across `22` groups):** `Food & drink` (`6,356`), `Bus stops` (`3,681`), `Education` (`2,346`), `Healthcare` (`2,324`), `Banks & ATMs` (`2,069`), `Employment hubs` (`1,649`), `Places of worship` (`1,482`), `Groceries` (`1,339`), `Pharmacies` (`964`), `Parks & play` (`750`), `Fitness` (`673`), `Public facilities` (`563`), `Fuel and charging` (`562`), `Water bodies` (`378`), `Shopping` (`172`), `Police` (`142`), `Metro` (`88`), `Veterinary` (`43`), `Rail stations` (`39`), `Childcare` (`34`), `Fire services` (`26`), `Waste and sewage` (`14`).

---

## 3. Geospatial Processing & Feature Engineering

### 3.1 Coordinate Projection (`EPSG:32643`)

All planar distances, radial counts, polygon clipping, areal weighting, and grid cells operate in **WGS 84 / UTM Zone 43N (`EPSG:32643`)** implemented in `urbanlens/geo.py` via Karney's (2011) conformal Krüger series expansion to order $O(n^3)$:
- **WGS 84 Ellipsoid & UTM Constants:** semi-major axis $a = 6{,}378{,}137.0\text{ m}$, flattening $f = 1 / 298.257223563$, central scale factor $k_0 = 0.9996$, central meridian $\lambda_0 = 75^\circ\text{ E}$, false easting $E_0 = 500{,}000.0\text{ m}$, third flattening $n = f / (2 - f)$, and rectifying radius factor $A = \frac{a}{1+n}\left(1 + \frac{n^2}{4} + \frac{n^4}{64}\right)$.
- **Verification Accuracy:** At central Bengaluru (`12.9716° N, 77.5946° E`), `geo.to_utm` produces `(781481.0203 m E, 1435426.4069 m N)` vs. the `pyproj` `EPSG:32643` reference `(781481.020 m E, 1435426.407 m N)` — absolute deviations of `0.000295 m` (`0.30 mm`) in easting and `0.000089 m` (`0.09 mm`) in northing (well within `< 1 mm`), with `from_utm` round-trip latitude precision `< 1e-7°`.
- **Planar Primitives:** `ring_area` (shoelace area), `clip_convex` (Sutherland–Hodgman clipping), `overlap_area` (outer ring clipped minus clipped inner holes), `point_in_polygon` (ray casting), `segment_distance` (exact point-to-polyline segment Euclidean distance), `haversine` (mean Earth diameter `12,742,000 m`), and `PointIndex` (500 m / 1,000 m uniform spatial hash with expanding-ring search up to `NEAREST_LIMIT = 8,000 m`).

### 3.2 1 km Bengaluru Spatial Grid Specification

- **Geometry & Indexing:** Square cells of side `cell_m = 1000` m (`URBANLENS_GRID_M`, default `1000`) aligned to integer multiples of `1,000` m in `EPSG:32643`, spanning indices `i ∈ [767, 800]` and `j ∈ [1420, 1453]` with cell identifier `"{i}_{j}"`.
- **Inclusion Criterion:** A cell is retained if and only if its UTM centroid `(cx, cy) = (gx + 500, gy + 500)` falls inside any of the 369 GBA 2025 ward polygons (`in_gba(cx, cy)`), yielding exactly **714 Bengaluru grid cells**.
- **Point-Grid Consistency & Feature Count:** Each cell's features equal `point_features(centroid_lat, centroid_lon)` augmented with exact 1 km × 1 km square-footprint demographic variables (`cell.population`, `cell.pop_density`, `cell.growth_2011_2025`), resulting in **168 feature keys** per grid cell. Grid artifacts are content-addressed in `data/grid-1000-<hash12>.json.gz` using a SHA-256 digest of `urbanlens/public/*` filenames/sizes, `scoring.json` bytes, `CELL`, and `b"grid-v2"`.

### 3.3 Complete Feature Extraction Inventory & Exact Formulas

Every point `(lat, lon)` evaluated through `urbanlens/features.py` produces a dictionary spanning the following groups (missing/out-of-coverage values remain `None`, never zero):

1. **Multi-Radius POI Counts & Nearest Distances (OSM):**
   - For each of the **22 bundled categories** (`BUNDLED`): counts `n300.<cat>`, `n500.<cat>`, `n1000.<cat>`, `n1500.<cat>` within radii $r \in \{300, 500, 1000, 1500\}\text{ m}$, and nearest straight-line UTM distance `nearest.<cat>` capped at `NEAREST_LIMIT = 8,000.0` m when no match exists within 8 km.
   - **Footfall Proxies:** `pois.n300` and `pois.n500` count all bundled named POIs within 300 m and 500 m excluding `NOT_DESTINATIONS = {"Water bodies", "Waste and sewage", "Employment hubs", "Bus stops"}`.
   - **Grid Business Density:** For grid scoring (`urbanlens/grid.py`), `business_density = round(sum(n500[k] for k in COMMERCIAL) / 0.785, 1)` outlets/km² across the 11 `COMMERCIAL` categories within a 500 m circle ($\pi \cdot 0.5^2 \approx 0.785\text{ km}^2$).
   - **Live-Only Overpass Features (when a cached snapshot exists within 50 m):** `n{300,500,1000,1500}.<cat>` and `nearest.<cat>` for the 5 `LIVE_ONLY` categories (`Parking`, `Clothing & retail`, `Electronics`, `Salons & beauty`, `Offices`), `road.density` ($\text{road\_km} / (\pi \cdot 1.5^2)$ in $\text{km}/\text{km}^2$), and `road.arterial_m` (nearest vertex distance to `motorway|trunk|primary|secondary`). Otherwise all 27 live-only keys remain `None`.

2. **Linear Flood Distance Decay (`urbanlens/features.py`, `scoring.json`):**
   - Evaluated inside GBA wards (`None` outside GBA). Given Euclidean UTM distance $d_i$ to flood point $i$ within `zero = 1,500 m` and `full = 300 m`:
     $$\text{decay}(d_i) = \begin{cases} 1.0, & d_i \le 300\text{ m} \\ \frac{1500 - d_i}{1500 - 300}, & 300 < d_i < 1500\text{ m} \\ 0.0, & d_i \ge 1500\text{ m} \end{cases}$$
   - Record severity weights $w_i$: `named_flood_prone` $= 1.0$, `named_low_lying` $= 0.8$, `vulnerable_unnamed` $= 0.6$.
   - `flood.exposure` $= \sum_i w_i \cdot \text{decay}(d_i)$, decomposed into `flood.flood_prone_exposure` (`record_type == "named_flood_prone"`) and `flood.waterlogging_exposure` (`named_low_lying` + `vulnerable_unnamed`), alongside `flood.n500` (count within 500 m) and `flood.nearest_m`.

3. **Drain Buffer Classes & Water Line Proximity:**
   - Exact point-to-polyline Euclidean distance in UTM metres (`segment_distance`) up to `1,500` m produces `drain.primary_m` and `drain.secondary_m`.
   - `drain.buffer_class` $\in \{0.0, 1.0, 2.0\}$ (`None` outside GBA): `2.0` if `drain.primary_m <= 50 m`, else `1.0` if `drain.secondary_m <= 35 m`, else `0.0`.
   - `water.line_m`: nearest BWSSB pipeline segment within `3,000` m (defaulting to `3000.0` m inside GBA if none within 3 km; `None` outside GBA).

4. **Air Quality:**
   - `air.aqi` and `air.station_m` from the nearest of the 11 CPCB/KSPCB stations within `8,000` m (`haversine`); `None` if no station lies within 8 km.

5. **Areal-Weighted Population & Matched-Footprint Growth (`2011 → 2025`):**
   - **2025 Gridded Catchment (`pop.r500`, `pop.r1000`, `pop.r1500`, `pop.coverage`, `cell.population`, `cell.pop_density`):** `ghs_population_in()` reads the 618 × 690 Copernicus GHS-POP 2025 100 m array (`dlon = 0.0008256165°`, `dlat = -0.0008256165°`). Interior pixels (`80.0 m` inside the circle/square boundary) are summed directly; boundary pixels are projected to UTM rectangles and clipped via `overlap_area / px_area`. Values are retained only if covered area share $\ge 0.50$ (`min_population_coverage = 0.5`), scaled by `1 / share` for circle catchments, and paired with GBA ward density `pop.density` from `ghs_pop_2025_wards.json.gz`.
   - **Census 2011 Ratios & Baseline (`pop.literacy`, `workers.r1000`, `households.r1000`, `pop.c11_coverage`):** `population_in()` clips 198 BBMP ward polygons against the 32-vertex UTM circle (or 1 km square) via `overlap_area`. Where 2011 coverage $\ge 50\%$, `workers.r1000 = round(pop_2025_est * (tot_2011_workers / tot_2011_pop))` and `households.r1000 = round(pop_2025_est * (tot_2011_households / tot_2011_pop))`. Where 2011 lacks coverage (outer GBA wards), demographic/literacy fields return `None`.
   - **Matched Spatial Footprint Growth (`pop.growth_2011_2025`, `pop.growth_cagr_2011_2025`, `cell.growth_2011_2025`):** Computed strictly when 2011 BBMP polygon coverage $\ge 50\%$ (**697 of 714** grid-cell centroids for 1 km circles; **703 of 714** for 1 km × 1 km grid squares). When `share_2011 < 0.999`, `ghs_population_in(..., census_only=True)` restricts 2025 pixel summation solely to pixels inside the 198-ward BBMP 2011 mask, preventing boundary-mismatch bias between 198 BBMP wards (`711.59 km²`) and 369 GBA wards (`717.19 km²`):
     $$\Delta_{\%} = \frac{P_{2025} - P_{2011}}{P_{2011}} \times 100, \qquad \text{CAGR}_{\%/\text{yr}} = \left[\left(\frac{P_{2025}}{P_{2011}}\right)^{1 / (2025 - 2011)} - 1\right] \times 100$$
     City-wide aggregates compare `8,443,675` (Census 2011, 198 BBMP wards) against `13,405,121` (GHS-POP 2025, 369 GBA wards): `+4,961,446` (`+58.76%`, CAGR `+3.36%/yr` over 14 years).

6. **Copernicus GLO-30 DEM Terrain Extraction (`scripts/build_elevation_layer.py`):**
   - Degree pixel spacing is converted to local metres at raster center latitude $\phi_c$:
     $$dy_m = |\Delta \phi| \times 111{,}320.0 = 30.9222\text{ m}, \qquad dx_m = |\Delta \lambda| \times 111{,}320.0 \cos(\phi_c) = 30.1327\text{ m}$$
   - Pixel-level terrain slope is computed via finite differences (`np.gradient(arr, dy_m, dx_m)`):
     $$\text{slope\_deg} = \frac{180}{\pi}\arctan\!\left(\sqrt{\left(\frac{\partial z}{\partial x}\right)^2 + \left(\frac{\partial z}{\partial y}\right)^2}\right)$$
   - Aggregated across all `1,056–1,107` DEM pixels inside each of the **714** UTM cells (`mean = 1,078.5` pixels/cell):
     - `elevation_m`: cell mean (`773.48–944.24 m`, city mean `890.61 m`)
     - `elevation_min_m`: cell minimum (`757.72–923.92 m`)
     - `slope_deg`: cell mean slope (`0.25°–7.32°`, city mean `3.46°`)
     - `relative_elevation_m`: `elevation_m` minus the mean `elevation_m` of up to 8 Moore $3 \times 3$ neighbouring cells (`-26.13` to `+26.93 m`).

---

## 4. Deterministic Scoring, Risk Caps, Confidence & Sensitivity Engine

All deterministic configuration parameters reside in `urbanlens/config/scoring.json` (`version: "2026.12-1"`), validated at module import time (`urbanlens/config/__init__.py`) to guarantee residential weights sum to `100`, commercial weights across all 8 parameters sum to `100` for every category, and indicator weights inside every residential parameter sum to `1.0`.

### 4.1 Normalization Functions & Rating Bands

Every non-`None` raw indicator $v$ is mapped onto $[0, 10]$ by `scoring.normalize` (`None` returns `None`):

| Type | Formula | Domain / Application |
|---|---|---|
| `decay` | $10$ if $v \le \text{full}$; $0$ if $v \ge \text{zero}$; $10 \cdot \frac{\text{zero} - v}{\text{zero} - \text{full}}$ otherwise | Distances (`m`) |
| `saturate` | $10 \cdot \min(1, \max(0, v / \text{target}))$ | Facility counts, population, workers, road density |
| `exp_penalty` | $10 \cdot \exp(-\max(0, v) / \text{scale})$ | `flood.exposure`, `comp.count` |
| `range` | $10 \cdot \min(1, \max(0, \frac{v - \text{worst}}{\text{best} - \text{worst}}))$ | `air.aqi`, `pop.literacy` |
| `band` | Piecewise linear interpolation across `[x, score]` breakpoints (clamped at endpoints) | `pop.density` |
| `map` | Discrete lookup table `values[str(int(v))]` | `drain.buffer_class` (`0→10`, `1→5`, `2→2.5`) |

**Suitability Rating Bands (`0.0–10.0`, 1 decimal place):** `≥ 9.0` Excellent suitability (`excellent`), `8.0–8.9` Very good suitability (`very-good`), `7.0–7.9` Good suitability (`good`), `6.0–6.9` Moderately good suitability (`moderate-good`), `5.0–5.9` Average suitability (`average`), `4.0–4.9` Below average suitability (`below-average`), `3.0–3.9` Poor suitability (`poor`), `< 3.0` Very poor suitability (`very-poor`).

### 4.2 Residential Suitability Score (RSS — 8 Parameters, 26 Indicators)

| Parameter (`key`) | Weight | Datasets | Indicators (`feature` · unit · weight · normalizer) |
|---|---:|---|---|
| **Healthcare accessibility** (`healthcare`) | **15%** | `osm` | `nearest.Healthcare` (m, `0.50`, `decay(500, 3000)`); `n1500.Healthcare` (`0.30`, `saturate(12)`); `nearest.Pharmacies` (m, `0.20`, `decay(400, 2000)`) |
| **Education accessibility** (`education`) | **10%** | `osm` | `nearest.Education` (m, `0.50`, `decay(500, 3000)`); `n1500.Education` (`0.40`, `saturate(15)`); `nearest.Childcare` (m, `0.10`, `decay(1000, 5000)`) |
| **Public transport and connectivity** (`transport`) | **15%** | `osm`, `osm_roads` | `nearest.Metro` (m, `0.35`, `decay(600, 5000)`); `n500.Bus stops` (`0.35`, `saturate(6)`); `nearest.Rail stations` (m, `0.10`, `decay(1500, 8000)`); `road.density` (km/km², `0.20`, `saturate(15)`) |
| **Environmental quality** (`environment`) | **15%** | `osm`, `aqi` | `air.aqi` (`0.40`, `range(best=50, worst=250)`); `n1000.Parks & play` (`0.30`, `saturate(5)`); `nearest.Parks & play` (m, `0.15`, `decay(300, 2000)`); `n1500.Water bodies` (`0.15`, `saturate(2)`) |
| **Water and civic infrastructure** (`civic`) | **10%** | `water`, `osm` | `water.line_m` (m, `0.45`, `decay(150, 1500)`); `nearest.Police` (m, `0.20`, `decay(1000, 5000)`); `nearest.Fire services` (m, `0.20`, `decay(2000, 8000)`); `n1000.Public facilities` (`0.15`, `saturate(4)`) |
| **Flood and drainage safety** (`flood`) | **20%** | `flood`, `drains` | `flood.exposure` (`0.75`, `exp_penalty(scale=2.8)`); `drain.buffer_class` (`0.25`, `map(0→10, 1→5, 2→2.5)`) |
| **Essential amenities** (`amenities`) | **10%** | `osm` | `nearest.Groceries` (m, `0.35`, `decay(300, 2000)`); `n1000.Groceries` (`0.20`, `saturate(8)`); `n1000.Banks & ATMs` (`0.20`, `saturate(6)`); `n1000.Food & drink` (`0.15`, `saturate(20)`); `nearest.Fuel and charging` (m, `0.10`, `decay(1000, 5000)`) |
| **Population and neighbourhood suitability** (`neighbourhood`) | **5%** | `ghs_pop_2025`, `census2011` | `pop.density` (persons/km², `0.70`, `band([[0,2],[3000,6],[8000,10],[30000,10],[50000,6],[80000,3]])`); `pop.literacy` (%, `0.30`, `range(best=90, worst=60)`) |

### 4.3 Commercial Suitability Score (CSS — 8 Parameters, 12 Business Categories)

All 12 business categories share the same 8 structural parameters (`demand`, `access`, `competition`, `connectivity`, `infrastructure`, `visibility`, `risk`, `parking`):
- **`demand`** (`ghs_pop_2025`, `census2011`, `osm`): `pop.r1000` (`@demand.population`, `saturate(@demand.population_target)`), `workers.r1000` (`@demand.workers`, `saturate(25000)`), `pois.n500` (`@demand.footfall`, `saturate(60)`), `anchor.n500` (`@demand.complementary`, `saturate(@complementary_target)`).
- **`access`** (`osm`): `n500.Bus stops` (`0.45`, `saturate(8)`), `nearest.Metro` (`0.35`, `decay(500, 3000)`), `pois.n300` (`0.20`, `saturate(25)`).
- **`competition`** (`osm`, `ghs_pop_2025`): `comp.count` (`0.50`, `exp_penalty(@competition.tolerance)`), `comp.pop_per_outlet` (`0.50`, `saturate(@competition.people_per_outlet)` where `comp.pop_per_outlet = round(pop / (comp.count + 1))`).
- **`connectivity`** (`osm`, `osm_roads`): `nearest.Metro` (`0.30`, `decay(800, 5000)`), `n1000.Bus stops` (`0.30`, `saturate(20)`), `nearest.Rail stations` (`0.10`, `decay(1500, 8000)`), `road.density` (`0.30`, `saturate(15)`).
- **`infrastructure`** (`osm`, `water`): `n500.Banks & ATMs` (`0.30`, `saturate(5)`), `n1000.Employment hubs` (`0.30`, `saturate(4)`), `water.line_m` (`0.20`, `decay(150, 1500)`), `n1000.Shopping` (`0.20`, `saturate(2)`).
- **`visibility`** (`osm_roads`): `road.arterial_m` (`1.00`, `decay(40, 600)`).
- **`risk`** (`flood`, `drains`, `aqi`): `flood.exposure` (`0.70`, `exp_penalty(2.8)`), `drain.buffer_class` (`0.15`, `map(0→10, 1→5, 2→2.5)`), `air.aqi` (`0.15`, `range(50, 250)`).
- **`parking`** (`osm_live`): `n500.Parking` (`0.70`, `saturate(3)`), `nearest.Fuel and charging` (`0.30`, `decay(800, 4000)`).
- **Default parameter weights (`default_weights`):** `demand=20, access=15, competition=15, connectivity=15, infrastructure=10, visibility=10, risk=10, parking=5`.

#### Category-Specific Parameter Weights & Calibration (`scoring.json`)

| Category Key (`name`) | Parameter Weights (`demand / access / comp / conn / infra / vis / risk / park`) | Demand Sub-Weights (`pop / work / foot / comp` · `pop_target`) | Competitors (Radius) | Tolerance / People-per-Outlet | Complementary (500 m Target) |
|---|---|---|---|---|---|
| `pharmacy` (Pharmacy) | `25 / 15 / 20 / 10 / 5 / 10 / 10 / 5` | `0.60 / 0.00 / 0.10 / 0.30` · `50,000` | `Pharmacies` (500 m) | `4` / `6,000` | `Healthcare` (`5`) |
| `restaurant` (Restaurant and cafe) | `20 / 15 / 15 / 10 / 10 / 15 / 10 / 5` | `0.25 / 0.20 / 0.30 / 0.25` · `60,000` | `Food & drink` (500 m) | `25` / `1,500` | `Education, Employment hubs, Fitness, Shopping, Offices` (`12`) |
| `supermarket` (Supermarket) | `25 / 10 / 15 / 15 / 10 / 5 / 10 / 10` | `0.80 / 0.00 / 0.10 / 0.10` · `70,000` | `Groceries` (1,000 m) | `10` / `8,000` | `Banks & ATMs, Pharmacies` (`6`) |
| `grocery` (Grocery store) | `25 / 15 / 20 / 5 / 5 / 10 / 10 / 10` | `0.75 / 0.00 / 0.15 / 0.10` · `45,000` | `Groceries` (500 m) | `6` / `3,000` | `Banks & ATMs, Pharmacies, Bus stops` (`8`) |
| `retail` (Clothing and retail) | `20 / 15 / 15 / 15 / 10 / 15 / 5 / 5` | `0.35 / 0.10 / 0.35 / 0.20` · `70,000` | `Clothing & retail, Shopping` (1,000 m) | `15` / `5,000` | `Food & drink, Banks & ATMs, Shopping` (`20`) |
| `education` (Educational institution) | `25 / 15 / 15 / 15 / 5 / 5 / 15 / 5` | `0.80 / 0.00 / 0.00 / 0.20` · `60,000` | `Education` (1,000 m) | `10` / `3,500` | `Parks & play, Childcare` (`4`) |
| `healthcare` (Healthcare facility) | `25 / 15 / 15 / 15 / 10 / 5 / 10 / 5` | `0.80 / 0.00 / 0.00 / 0.20` · `60,000` | `Healthcare` (1,000 m) | `8` / `4,000` | `Pharmacies` (`5`) |
| `office` (Office space) | `15 / 15 / 5 / 30 / 20 / 5 / 5 / 5` | `0.20 / 0.60 / 0.00 / 0.20` · `60,000` | `Offices` (1,000 m) | `40` / `500` | `Food & drink, Banks & ATMs, Fitness` (`25`) |
| `fitness` (Fitness centre) | `25 / 15 / 15 / 10 / 5 / 10 / 10 / 10` | `0.55 / 0.25 / 0.10 / 0.10` · `60,000` | `Fitness` (1,000 m) | `5` / `10,000` | `Parks & play, Food & drink` (`10`) |
| `electronics` (Electronics store) | `20 / 15 / 15 / 15 / 10 / 15 / 5 / 5` | `0.40 / 0.10 / 0.30 / 0.20` · `80,000` | `Electronics` (1,000 m) | `6` / `15,000` | `Shopping, Banks & ATMs` (`6`) |
| `salon` (Salon and beauty services) | `25 / 15 / 15 / 10 / 5 / 15 / 10 / 5` | `0.60 / 0.10 / 0.20 / 0.10` · `50,000` | `Salons & beauty` (500 m) | `6` / `4,000` | `Fitness, Food & drink` (`10`) |
| `other` (Other businesses) | `20 / 15 / 15 / 15 / 10 / 10 / 10 / 5` | `0.50 / 0.10 / 0.30 / 0.10` · `60,000` | `[]` (500 m) | `10` / `5,000` | `Banks & ATMs, Food & drink` (`10`) |

- **Analytical Market Opportunity Indicator (`scoring.opportunity`):**
  $$\text{opportunity} = S_{\text{demand}} \times \left(\frac{S_{\text{competition}}}{10}\right) \times \min\!\left(1, \frac{\bar{S}_{\text{access,connectivity}}}{5}\right) \times \min\!\left(1, \frac{S_{\text{risk}}}{5}\right)$$
  Classified as `Strong` ($\ge 6.5$), `Moderate` ($\ge 4.5$), `Limited` ($\ge 2.5$), or `Weak` ($< 2.5$). Opportunity Finder (`intel.opportunities`) excludes any category whose data coverage is `< 0.70` (`MIN_RANK_COVERAGE = 0.7`).
- **Competition Level:** Ratio $r = \text{comp.count} / \text{tolerance}$ maps to `Low` ($r < 0.5$), `Moderate` ($r < 1.2$), `High` ($r < 2.5$), or `Very High` ($r \ge 2.5$).

### 4.4 Missing-Data Non-Imputation & Renormalization Rule

In deterministic scoring (`urbanlens/scoring.py`), missing indicators remain `None` and are **never imputed as zero**, preventing absent datasets (such as unrefreshed live OSM tags or out-of-coverage Census 2011 outer wards) from artificially depressing site ratings:
1. Inside parameter $p$, let $I_{\text{avail}}$ be the subset of indicators with non-`None` values. Parameter coverage is $\text{cov}_p = \frac{\sum_{i \in I_{\text{avail}}} w_i}{\sum_{i \in I_p} w_i}$.
2. Parameter $p$ is scored if and only if $\text{cov}_p \ge 0.50$ (`min_parameter_coverage = 0.5`), yielding $S_p = \frac{\sum_{i \in I_{\text{avail}}} w_i s_i}{\sum_{i \in I_{\text{avail}}} w_i}$; otherwise $S_p = \text{None}$ (`status = "insufficient"`).
3. Overall suitability aggregates strictly over the set $P_{\text{scored}}$ of parameters with non-`None` scores:
   $$S_{\text{overall}} = \frac{\sum_{p \in P_{\text{scored}}} W_p S_p}{\sum_{p \in P_{\text{scored}}} W_p}, \qquad W_{p,\text{eff}} = \frac{100 \cdot W_p}{\sum_{q \in P_{\text{scored}}} W_q}$$
4. Overall coverage is $\text{cov}_{\text{overall}} = \frac{\sum_{p \in P_{\text{scored}}} W_p \cdot \text{cov}_p}{\sum_{p \in P} W_p}$; assessments with $\text{cov}_{\text{overall}} < 0.60$ (`provisional_below_coverage = 0.6`) are explicitly flagged `provisional = True`.

### 4.5 Risk Screening & Hard Risk Cap Tiers (`urbanlens/risk.py`)

Seven hazard/exposure items are evaluated on a 5-tier ordinal scale (`Very Low`, `Low`, `Moderate`, `High`, `Very High`):
1. `flood` (`flood.flood_prone_exposure`, `proximity_screening`): thresholds `< 0.25 / 1.0 / 2.5 / 4.5`.
2. `waterlogging` (`flood.waterlogging_exposure`, `proximity_screening`): thresholds `< 0.25 / 1.0 / 2.5 / 4.5`.
3. `drainage` (`drain.buffer_class`, `proximity_screening`): `2 → High` (≤50 m primary buffer), `1 → Moderate` (≤35 m secondary buffer), `0 → Low` (if `secondary_m < 100` or `primary_m < 120`) else `Very Low`.
4. `air` (`air.aqi`, `historical_observation`): thresholds `< 50 / 100 / 200 / 300`.
5. `heat` (`unavailable`): always `level = None`, listed under `unavailable`.
6. `emergency` (`proximity_screening`): worst tier across `nearest.Healthcare` (`< 1000 / 2000 / 3500 / 5000` m) and `nearest.Fire services` (`< 2000 / 4000 / 6000 / 8000` m).
7. `disruption` (`flood.n500`, `proximity_screening`): thresholds `< 1 / 2 / 4 / 7` points.

**Hard Cap Rule:** Let $L_{\text{cap}} = \max_{k \in \{\text{flood}, \text{waterlogging}, \text{drainage}\}} \text{level}_k$. The risk-adjusted rating is:
$$S_{\text{adjusted}} = \min\!\big(S_{\text{overall}},\; \text{cap}(L_{\text{cap}})\big), \quad \text{where } \text{cap}(\text{Very High}) = 4.0,\; \text{cap}(\text{High}) = 6.0,\; \text{cap}(\text{Moderate}) = 8.5$$
Locations with `Low` or `Very Low` primary risk receive no cap.

### 4.6 5-Factor Data Confidence Score (`urbanlens/confidence.py`, `urbanlens/datasets.py`)

Each dataset $d$ has five quality components in $[0, 1]$ weighted by `component_weights`: `completeness = 0.20`, `reliability = 0.25`, `recency = 0.20`, `positional = 0.15`, `coverage = 0.20` (sum $= 1.00$). At query time, `overrides_for(features, live)` updates spatial coverage for `ghs_pop_2025` (`pop.coverage`), `census2011` (`pop.c11_coverage`), `aqi` positional accuracy (`max(0, 1 - air.station_m / 8000)`), live OSM snapshots (`1.0` if live else `0.0`), and out-of-GBA `flood`/`drains`/`water` (`0.0`). Assessment confidence is:
$$C_{\text{assessment}} = 10 \times \frac{\sum_{p \in P} W_p \cdot \text{eff}_p}{\sum_{p \in P} W_p}, \qquad \text{eff}_p = \begin{cases} \text{cov}_p \cdot \frac{1}{|D_p|} \sum_{d \in D_p} c_d, & S_p \ne \text{None} \\ 0, & S_p = \text{None} \end{cases}$$
Confidence is always displayed alongside, and never merged into, suitability.

### 4.7 ±10% Weight Perturbation Sensitivity Analysis (`scoring.sensitivity_analysis`)

For every scored parameter $k \in P_{\text{scored}}$ with unrounded raw score $s_k$, baseline weight $w_k$, and total scored weight $W_{\text{total}} = \sum_{j \in P_{\text{scored}}} w_j$, UrbanLens perturbs $w_k$ by $\pm 10\%$ one at a time and renormalizes the remaining parameters:
$$S_k^{(-10\%)} = \frac{0.9 w_k s_k + \sum_{j \ne k} w_j s_j}{0.9 w_k + (W_{\text{total}} - w_k)}, \qquad S_k^{(+10\%)} = \frac{1.1 w_k s_k + \sum_{j \ne k} w_j s_j}{1.1 w_k + (W_{\text{total}} - w_k)}$$
Across all perturbations and the baseline raw score, the engine reports `min_score`, `max_score`, `max_delta`, per-parameter `swing = |S_k^{(+10\%)} - S_k^{(-10\%)}|`, `baseline_weight_sum`, `effective_weight_sum`, `scoring_version` (`2026.12-1`), `assessed_at`, top 5 positive indicators (`score ≥ 7.0`), top 5 negative indicators (`score < 5.0`), and all `missing_indicators`.

---

## 5. Road-Network Accessibility & Caching

### 5.1 Valhalla Integration (`urbanlens/routing.py`, `urbanlens/catchment.py`)

- **Service Endpoint & Costing:** Connects via `httpx.get` to `URBANLENS_VALHALLA` (default `https://valhalla1.openstreetmap.de`, configurable to a self-hosted Valhalla instance; timeout `URBANLENS_VALHALLA_TIMEOUT = 8.0 s` for `/route`, `max(timeout, 15.0) s` for `/isochrone`). Supports three travel modes mapped to Valhalla costings: `walk → pedestrian`, `drive → auto`, `bicycle → bicycle` (alias `cycle`).
- **Route Geometry & Units:** Queries Valhalla `/route` with `"units": "kilometers"`. Leg geometries encoded in Valhalla precision-6 polyline format (`encode_polyline6` / `decode_polyline6`, integer scaling factor $10^6$) are decoded, deduplicated at leg junctions, and converted into `road_distance_m` (metres, 1 decimal) and `travel_time_min` (minutes, 1 decimal), alongside Haversine `straight_line_distance_m`.
- **Isochrones & Catchments:** `/api/routing/isochrones` queries default contour bands `ISOCHRONE_MINUTES = (5, 10, 15, 20, 30)` min (API accepts integers `1–60`), while `/api/catchment` aggregates 2025 GHS-POP population (or 200 m Census 2011 fallback) and OSM facility counts inside presets (`residential`: walk 5/10/15, drive 15; `commercial`: walk 5/10, drive 15/20).
- **Nearest-Access Multi-Facility Routing:** `/api/routing/nearest-access` resolves nearest targets via `PointIndex.nearest(..., 8000)` for 6 default facility categories (`hospital → Healthcare`, `metro → Metro`, `bus_stop → Bus stops`, `school → Education`, `pharmacy → Pharmacies`, `fire_station → Fire services`, plus optional `park → Parks & play`) and executes uncached Valhalla fetches concurrently via `ThreadPoolExecutor(max_workers=min(4, len(to_fetch)))`.

### 5.2 SQLite `route_cache` & Strict Offline Fallback Contract

- **Deterministic Cache Keys:**
  - Point-to-point route: `sha256("route|{mode}|{from_lat:.5f},{from_lon:.5f}->{to_lat:.5f},{to_lon:.5f}")[:40]`
  - Isochrone: `sha256("iso|{mode}|{minutes}|{lat:.5f},{lon:.5f}")[:40]`
- **Write Policy:** Only verified `valhalla_road_network` responses are persisted into SQLite `route_cache`; fallback results on transient failures are **never cached**.
- **Strict Fallback Contract:** When Valhalla is unreachable (`httpx.HTTPError`), times out, or fails schema validation on an uncached query:
  - `routing_source = "straight_line_fallback"`, `method = "straight_line_approximation"`, `is_fallback = True`, `confidence_reduced = True`, `confidence = "reduced"`.
  - `road_distance_m = None` and `travel_time_min = None` — straight-line distances are **never** disguised as road travel times.
  - Isochrone fallback generates 48-vertex UTM circular buffers using `FALLBACK_SPEEDS_KMH = {"walk": 4.8, "drive": 22.0, "bicycle": 14.0}` km/h, explicitly labelled `"straight-line buffer"` with `confidence_reduced = True`.

---

## 6. Machine Learning Layer: Models, Training, Validation & Results

All five ML models are trained reproducibly over the **714 Bengaluru 1 km grid cells** by `scripts/train_ml.py` and serialized into `urbanlens/models/ml_bundle.joblib` (`1,354,912` bytes, `joblib.dump(..., compress=3)`) and `urbanlens/models/ml_metrics.json` (`18,208` bytes).

### 6.1 Preprocessing & Strict Separation from Deterministic Scoring

- **Feature Matrix ($714 \times 49$):** The unsupervised pipeline ingests **49 features**: 38 raw spatial/demographic/environmental indicators (`nearest.{Metro, Bus stops, Rail stations, Healthcare, Education, Parks & play, Groceries, Shopping, Employment hubs, Waste and sewage, Water bodies}`, `n1000.{Metro, Bus stops, Healthcare, Education, Parks & play, Food & drink, Shopping, Employment hubs}`, `n500.{Food & drink, Groceries}`, `pois.n300`, `pois.n500`, `flood.exposure`, `flood.flood_prone_exposure`, `flood.waterlogging_exposure`, `flood.n500`, `drain.buffer_class`, `drain.primary_m`, `drain.secondary_m`, `water.line_m`, `air.aqi`, `air.station_m`, `cell.pop_density`, `pop.r1000`, `workers.r1000`, `households.r1000`, `pop.literacy`), 9 deterministic scores (`score.{residential, residential_adjusted, commercial, healthcare, education, transport, environment, business_density, infrastructure}`), plus `flood_records` and ordinal `risk.flood_level`.
- **Pipeline:** `Pipeline([("imputer", SimpleImputer(strategy="median")), ("scaler", StandardScaler())])`. Median imputation is confined strictly inside the ML pipeline so deterministic `scoring.py` remains untouched (`None` is never imputed in RSS/CSS).

### 6.2 Unsupervised Models (3)

#### Model 1: Urban Archetype Clustering (`PCA(n_components=3) + KMeans`)
- **Dimensionality Reduction:** `PCA(n_components=3, random_state=42)` reduces the 49 standardized indicators to 3 orthogonal components to prevent multi-radius distance correlations from dominating K-Means Euclidean centroids. Explained variance ratios: **PC1 `0.3364`**, **PC2 `0.1090`**, **PC3 `0.0614`**, cumulative **`pca_variance_explained = 0.5068` (`50.68%`)**.
- **Cluster Selection (`KMeans(n_init="auto", random_state=42)` over $k \in \{3, 4, 5, 6\}$):**
  - `k = 3`: Silhouette = `0.3543`
  - **`k = 4`: Silhouette = `0.3687` (selected optimal; inertia = `5538.87`)**
  - `k = 5`: Silhouette = `0.3285`
  - `k = 6`: Silhouette = `0.2988`

| Cluster ID | Archetype Label | Cells (% of 714) | Adj. RSS | Comm. | Trans. | Env. | Flood Exp. | Mean AQI | Pop. Density (`/km²`) | POIs (500 m) | Metro Dist. (m) | Water Line (m) |
|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **0** | **Peripheral Developing Fringe** | **231** (32.4%) | `5.69` | `3.16` | `2.80` | `4.84` | `0.33` | `92.52` | `8,225.67` | `3.00` | `4,278.21` | `939.78` |
| **1** | **Transit-Rich Commercial Core** | **91** (12.7%) | `8.10` | `7.76` | `7.79` | `7.89` | `1.90` | `106.92` | `38,485.41` | `78.20` | `1,610.19` | `206.86` |
| **2** | **Flood-Prone Dense Urban Belt** | **130** (18.2%) | `6.64` | `5.81` | `6.41` | `6.83` | `2.81` | `96.84` | `48,117.94` | `15.56` | `2,235.24` | `361.75` |
| **3** | **Green Established Residential** | **262** (36.7%) | `7.44` | `4.58` | `5.04` | `7.17` | `0.90` | `89.14` | `6,763.97` | `17.25` | `2,709.41` | `382.15` |

#### Model 2: Infrastructure & Hazard Outlier Detection (`IsolationForest`)
- **Configuration:** `IsolationForest(n_estimators=100, contamination=0.05, max_samples="auto", random_state=42)` fitted on $X_{\text{scaled}}$ ($714 \times 49$); anomaly score $= -\text{decision\_function}(X_{\text{scaled}})$.
- **Summary:** Flags **`36` cells** (**`5.04%`** outlier rate).

| Rank | Cell ID | Ward (Corporation) | Lat, Lon | Anomaly Score | Top Standardized Deviation Drivers (`σ`) |
|---:|---|---|---|---:|---|
| **1** | `782_1435` | Ashokanagar (Central) | `12.972171, 77.603993` | `0.1406` | high food & drink within 500 m (`+13.0σ`); high business density (/km²) (`+10.4σ`); high shopping within 1 km (`+9.3σ`) |
| **2** | `787_1435` | Indiranagar (Central) | `12.971706, 77.650047` | `0.0934` | high groceries within 500 m (`+5.8σ`); high business density (/km²) (`+5.1σ`); high POIs within 500 m (`+4.8σ`) |
| **3** | `786_1436` | Indiranagar (Central) | `12.980833, 77.640931` | `0.0911` | high POIs within 300 m (`+10.2σ`); high POIs within 500 m (`+7.8σ`); high business density (/km²) (`+7.7σ`) |
| **4** | `786_1435` | Jogpalya (Central) | `12.971799, 77.640836` | `0.0889` | high food & drink within 1 km (`+7.7σ`); high healthcare within 1 km (`+5.8σ`); high food & drink within 500 m (`+5.5σ`) |
| **5** | `784_1431` | A Adugodi (South) | `12.935853, 77.622036` | `0.0873` | high food & drink within 1 km (`+6.1σ`); high POIs within 300 m (`+5.9σ`); high food & drink within 500 m (`+5.9σ`) |
| **6** | `783_1431` | Kormangala West (South) | `12.935945, 77.612827` | `0.0747` | high food & drink within 500 m (`+7.2σ`); high business density (/km²) (`+6.1σ`); high POIs within 300 m (`+5.3σ`) |
| **7** | `794_1434` | Priyadarshini Ward (East) | `12.962008, 77.714421` | `0.0736` | high groceries within 500 m (`+7.0σ`); high business density (/km²) (`+5.9σ`); high food & drink within 500 m (`+5.3σ`) |
| **8** | `776_1438` | Nagapura (West) | `12.999820, 77.549002` | `0.0692` | high POIs within 300 m (`+5.3σ`); high POIs within 500 m (`+4.5σ`); high business density (/km²) (`+4.5σ`) |
| **9** | `778_1435` | Cottonpete (Central) | `12.972537, 77.567148` | `0.0648` | high flood exposure index (`+5.2σ`); high flood-prone exposure (`+5.1σ`); high nearby flood points (500 m) (`+4.1σ`) |
| **10** | `783_1438` | Pulakeshi Nagar (North) | `12.999178, 77.613487` | `0.0545` | high drain buffer class (`+4.2σ`); high business density (/km²) (`+3.6σ`); high POIs within 300 m (`+3.5σ`) |

#### Model 3: Peer Similarity Search (`NearestNeighbors`)
- **Formulation:** `NearestNeighbors(n_neighbors=6, metric="cosine")` on $X_{\text{scaled}}$ ($714 \times 49$). For cell $i$ and neighbour $j \ne i$, similarity is $1.0 - d_{\text{cosine}}(\mathbf{z}_i, \mathbf{z}_j) = \frac{\mathbf{z}_i \cdot \mathbf{z}_j}{\|\mathbf{z}_i\|_2 \|\mathbf{z}_j\|_2}$, returning the top 5 non-self peer cells sorted in descending similarity order.

### 6.3 Supervised Models (2) with 5-Fold Spatial Block CV + TreeSHAP

To prevent spatial autocorrelation leakage between adjacent 1 km cells, both supervised models are validated via **5-fold Spatial Block Cross-Validation** (`GroupKFold(n_splits=5)`) over **41 spatial blocks** of width `5 km × 5 km` (`group_id = "{i // 5}_{j // 5}"`).

#### Model 4: Flood Susceptibility (`XGBClassifier`)
- **Hyperparameters:** `objective="binary:logistic"`, `n_estimators=150`, `max_depth=3`, `learning_rate=0.05`, `subsample=0.8`, `colsample_bytree=0.8`, `reg_lambda=2.0`, `scale_pos_weight=0.2081` ($n_{\text{neg}} / n_{\text{pos}} = 123 / 591 = 0.208122$), `eval_metric="logloss"`, `random_state=42`.
- **Target & Class Balance:** Binary target $y = 1$ if `flood_records > 0` or `flood.flood_prone_exposure >= 0.5`, else $0$. Across 714 cells: **`n_pos = 591`**, **`n_neg = 123`** (`base_rate = 0.8277`).
- **Strict 11-Feature Anti-Leakage Allowlist (`assert_no_flood_leakage`):** Programmatically locks features to `FLOOD_FEATURES` and rejects any `flood.*` variable or `FLOOD_FORBIDDEN_EXACT` (`flood_records`, `risk.flood_level`, `score.residential`, `score.residential_adjusted`, `score.environment`).
- **Spatial Block CV OOF Metrics:**
  - **ROC-AUC:** **`0.7656`**
  - **PR-AUC:** **`0.9384`**
  - **Brier Score:** **`0.1686`**
- **Predicted Band Distribution (714 cells):** `Low (<0.25)`: **91** · `Moderate (0.25–0.50)`: **123** · `Elevated (0.50–0.75)`: **146** · `High (≥0.75)`: **354**.

| Rank | Feature Name | Description | Mean `\|SHAP\|` (TreeExplainer) |
|---:|---|---|---:|
| 1 | `cell.pop_density` | Population density (GHS-POP 2025) | `0.7030` |
| 2 | `pois.n500` | POIs within 500 m | `0.6641` |
| 3 | `slope_deg` | Terrain slope (°) | `0.2672` |
| 4 | `drain.primary_m` | Primary drain distance (m) | `0.2182` |
| 5 | `nearest.Water bodies` | Distance to water bodies (m) | `0.1551` |
| 6 | `elevation_min_m` | Minimum elevation (m) | `0.1435` |
| 7 | `drain.secondary_m` | Secondary drain distance (m) | `0.1364` |
| 8 | `elevation_m` | Mean elevation (m) | `0.1030` |
| 9 | `relative_elevation_m` | Relative elevation vs 3×3 neighbours (m) | `0.0702` |
| 10 | `score.business_density` | Business density (/km²) | `0.0478` |
| 11 | `drain.buffer_class` | Drain buffer class (`0`, `1`, `2`) | `0.0000` |

#### Model 5: Commercial Market-Gap (`LGBMRegressor`)
- **Hyperparameters:** `boosting_type="gbdt"`, `n_estimators=180`, `max_depth=4`, `num_leaves=15`, `learning_rate=0.05`, `subsample=0.8`, `colsample_bytree=0.8`, `reg_lambda=2.0`, `min_child_samples=20`, `random_state=42`.
- **Target & Residual Classification:** Trained on $y_{\log} = \ln(1 + \text{n1000.}\langle\text{target}\rangle)$. Out-of-fold Spatial Block CV predictions are inverted to expected counts $\hat{y} = \max(0, \exp(\hat{y}_{\log}) - 1)$. Residual gap $g_i = \hat{y}_i - y_i$ is standardized as $z_i = (g_i - \mu_g) / \sigma_g$:
  - **`Underserved Opportunity`:** $z_i \ge +0.5$ and $g_i > 0$
  - **`Saturated`:** $z_i \le -0.5$ and $g_i < 0$
  - **`Balanced Market`:** otherwise
- **Strict 20-Feature Anti-Leakage Rule (`assert_no_commercial_leakage`):** Each model receives 12 base context features (`cell.pop_density`, `pop.r1000`, `pop.growth_2011_2025`, `nearest.Metro`, `nearest.Bus stops`, `n1000.Metro`, `n1000.Bus stops`, `nearest.Employment hubs`, `n1000.Employment hubs`, `air.aqi`, `flood.exposure`, `elevation_m`) plus 8 non-target `n1000.*` complementary counts from `{Food & drink, Healthcare, Groceries, Shopping, Pharmacies, Education, Banks & ATMs, Fitness, Parks & play}`. Programmatic assertions forbid target counts/distances at all radii (`nearest`, `n300`, `n500`, `n1000`, `n1500`), `pois.n300`, `pois.n500`, and all `score.*` columns.

| Trained Target (Mapped UrbanLens Categories) | Log $R^2$ | Count $R^2$ | Count MAE | Log MAE | Mean Actual | Mean Expected | Residual Mean ± Std | Status Counts (`Underserved / Balanced / Saturated`) | Top 3 Mean `\|SHAP\|` Drivers |
|---|---:|---:|---:|---:|---:|---:|---:|---|---|
| **Food & drink** (`restaurant` direct) | **`0.8270`** | `0.7091` | **`10.5069`** | `0.4779` | `26.2073` | `22.6552` | `-3.5521 ± 21.2118` | `95 / 504 / 115` | `n1000.Banks & ATMs` (`0.5909`), `n1000.Fitness` (`0.2089`), `n1000.Groceries` (`0.1774`) |
| **Healthcare** (`healthcare` direct) | **`0.7165`** | `0.6957` | **`4.0167`** | `0.4794` | `9.4342` | `8.2327` | `-1.2014 ± 6.4127` | `143 / 434 / 137` | `n1000.Groceries` (`0.3311`), `n1000.Banks & ATMs` (`0.2073`), `n1000.Pharmacies` (`0.1322`) |
| **Groceries** (`grocery` direct, `supermarket` grouped OSM) | **`0.7494`** | `0.7331` | **`2.1656`** | `0.3905` | `5.5126` | `5.0456` | `-0.4670 ± 3.3825` | `147 / 424 / 143` | `n1000.Pharmacies` (`0.2864`), `n1000.Banks & ATMs` (`0.2523`), `n1000.Food & drink` (`0.2215`) |
| **Shopping** (`retail` partial OSM proxy) | **`0.3450`** | `0.2293` | **`0.6416`** | `0.3069` | `0.7465` | `0.5855` | `-0.1610 ± 1.3358` | `106 / 506 / 102` | `n1000.Food & drink` (`0.1337`), `n1000.Pharmacies` (`0.0692`), `n1000.Groceries` (`0.0564`) |

*(Full top-6 SHAP rankings per category are stored in `urbanlens/models/ml_metrics.json`: e.g., `Pharmacies` `0.1646`, `Employment hubs` `0.1379`, `Education` `0.0962` for Food & drink; `Food & drink` `0.1314`, `Bus stops` `0.1145`, `Parks & play` `0.0741` for Healthcare; `Healthcare` `0.1213`, `Education` `0.0579`, `Shopping` `0.0524` for Groceries; `Banks & ATMs` `0.0446`, `nearest.Metro` `0.0353`, `pop.r1000` `0.0350` for Shopping.)*  
Categories without trained models (`pharmacy`, `education`, `office`, `fitness`, `electronics`, `salon`, `other`) transparently return `supported: false, status: "unsupported"`.

---

## 7. Complete Software Stack, Libraries & Versions

All runtime and build versions verified directly against `.venv`, `node`, `npm`, `frontend/node_modules`, and `compose.yaml`:

| Layer | Component / Package | Exact Installed Version | Specification (`requirements.txt` / `package.json`) | Role |
|---|---|---|---|---|
| **Runtime** | Python | `3.13.18` | `3.11–3.13` | Backend execution environment |
| **Runtime** | Node.js / npm | `v26.15.0` / `11.21.3` | `Node 22.12+` | Frontend toolchain & bundler |
| **Runtime** | TypeScript | `5.9.3` | `^5.9.0` | Static type checking (`tsc --noEmit`) |
| **Backend / API** | `fastapi` | `0.168.1` | `>=0.115,<1` | REST API framework & OpenAPI schema |
| **Backend / API** | `uvicorn` | `0.58.0` | `>=0.32,<1` | ASGI server |
| **Backend / API** | `starlette` | `1.10.0` | (via `fastapi`) | ASGI routing, responses & `TestClient` |
| **Backend / API** | `pydantic` | `2.14.4` | `>=2.0,<3` | Request validation & bounds checking |
| **Backend / API** | `httpx` | `0.29.0` | `>=0.28,<1` | Async/sync HTTP client (Overpass, Nominatim, Valhalla, LLMs) |
| **Backend / API** | `cryptography` | `50.0.2` | `>=44,<51` | Salted `Scrypt` password derivation |
| **Database** | `sqlalchemy` | `2.1.10` | `>=2.0,<3` | Core SQL abstraction & schema DDL |
| **Database** | `psycopg` (`psycopg[binary]`) | `3.3.10` | `>=3.2,<4` | PostgreSQL/PostGIS driver |
| **Database** | SQLite / PostGIS Docker | stdlib `sqlite3` / `postgis/postgis:16-3.4` | Built-in / `compose.yaml` | Local persistence & optional spatial DB |
| **ML & Scientific** | `scikit-learn` | `1.10.0` | `>=1.6,<2` | `Pipeline`, `SimpleImputer`, `StandardScaler`, `PCA`, `KMeans`, `IsolationForest`, `NearestNeighbors`, `GroupKFold`, metrics |
| **ML & Scientific** | `xgboost` | `3.4.1` | `>=2.1,<4` | `XGBClassifier` flood susceptibility |
| **ML & Scientific** | `lightgbm` | `4.7.0` | `>=4.5,<5` | `LGBMRegressor` commercial market-gap |
| **ML & Scientific** | `shap` | `0.54.1` | `>=0.46,<1` | `TreeExplainer` feature attributions |
| **ML & Scientific** | `numpy` | `2.5.5` | `>=1.26,<3` | Raster, matrix & spatial math |
| **ML & Scientific** | `pandas` | `3.1.2` | `>=2.2,<4` | Tabular data utilities |
| **ML & Scientific** | `scipy` | `1.18.1` | (ML dependency) | Numerical backend for `scikit-learn`/`shap` |
| **ML & Scientific** | `joblib` | `1.6.0` | `>=1.4,<2` | Compressed model bundle serialization |
| **GIS / Raster** | `rasterio` | `1.5.2` | `>=1.4,<2` | Windowed GeoTIFF reading (`GHS-POP`, `GLO-30`) |
| **GIS / Raster** | `pillow` | `13.0.0` | `>=10.0,<14` | Fallback GeoTIFF tag reader & test fixture writer |
| **GIS / Projection** | `urbanlens/geo.py` | Built-in | — | Karney (2011) `EPSG:32643` projection (`pyproj` not required in runtime `.venv`) |
| **PDF / Fonts** | `reportlab` | `4.5.1` | `>=4.2,<5` | A4 PDF report generation |
| **PDF / Fonts** | `NotoSansKannada.ttf` | Bundled (`OFL.txt`) | — | Kannada Unicode glyph rendering in buyer PDFs |
| **External APIs** | Overpass / Nominatim / Valhalla | Public defaults | Env-overridable | Live OSM refresh, geocoding, road routing & isochrones |
| **Frontend** | `react` / `react-dom` | `19.3.1` / `19.3.1` | `^19.2.0` | Single-page application UI |
| **Frontend** | `leaflet` | `1.9.4` | `^1.9.4` | Interactive slippy maps (`tile.openstreetmap.org`), cell choropleths, route polylines |
| **Frontend** | `recharts` | `3.11.3` | `^3.8.0` | Score contribution, histogram, comparison bar & radar charts |
| **Frontend** | `vite` | `7.3.8` | `^7.0.0` | ESNext build & dev proxy |
| **Frontend Types** | `@types/leaflet`, `@types/react`, `@types/react-dom` | `1.9.23`, `19.3.4`, `19.3.0` | `^1.9.12`, `^19.2.0`, `^19.2.0` | Strict TypeScript definitions |
| **Testing** | Python `unittest` + `TestClient` + `tsc` | Stdlib + `starlette` + `tsc 5.9.3` | — | 60-test verification suite + strict TS check |

---

## 8. Verification, Testing & Quality Assurance

All verification commands are executed directly against the repository's `.venv` and `frontend` toolchain:

### 8.1 Automated Python Test Suite (60/60 Passing Tests)

Command: `./.venv/bin/python -m unittest discover -s tests -v`

| Test Module | Test Count | Validated Capabilities & Invariants |
|---|---:|---|
| `tests/test_app.py` | **4** | SPA asset delivery; 2,495+ `/api/areas` catalog entries including 369 `ward-*` records; Overpass refresh snapshot persistence & 503 failure handling; PDF/CSV exports; scrypt signup/login/logout & coordinate-validated issue reports |
| `tests/test_intelligence.py` | **28** | Hand-computed indicator normalization (`decay`, `saturate`, `exp_penalty`, `range`, `band`, `map`); `scoring.json` sum validation; missing-data renormalization (`None` ≠ `0`); 12-category commercial differentiation; hard risk caps (`4.0`, `6.0`, `8.5`); evidence labeling; `EPSG:32643` accuracy (`< 1 mm` vs. `pyproj` reference); polygon clipping; out-of-coverage `None` population behavior; grid-equals-point consistency across 714 cells; ≥2 km site separation; non-double-counting scenario rules; offline catchment fallback; AI numeric grounding guard |
| `tests/test_ml.py` | **6** | Lazy auto-training when `ml_bundle.joblib` is absent; 714-cell PCA+KMeans clustering & silhouette bounds; ~5% IsolationForest outlier rate & top-10 anomaly drivers; cosine NearestNeighbors non-self top-5 ranking; `< 1,000 m` point snapping; `/api/ml/*` schemas & 404/422 handling |
| `tests/test_phase1.py` | **9** | Valhalla precision-6 polyline round-trip; SQLite `route_cache` hit on simulated offline mode; strict straight-line fallback (`road_distance_m=None`, `travel_time_min=None`, `confidence_reduced=True`, never cached); 5–30 min walk/drive/bicycle isochrones; `/api/routing/nearest-access` parallel 6-facility & custom subsets; CAGR math; GeoTIFF ingestion into 369 GBA wards; 714-cell Grid/ML ID & coordinate alignment |
| `tests/test_phase2.py` | **6** | 369 GBA ward coverage (`12.5M–14.5M` bounds, exact `13,405,121` total) & absence of stale `worldpop2025` rows in JSON/SQLite; matched-footprint `2011 → 2025` growth math & outer-GBA `None` workers/literacy; Copernicus GLO-30 DEM realistic Bengaluru bounds across 714 cells (`650–1,050 m` elev, `0–35°` slope, `±60 m` rel elev); programmatic `assert_no_flood_leakage` & `assert_no_commercial_leakage` rejection tests; Spatial Block CV metrics & 3 SHAP drivers per cell; `/api/ml/flood-susceptibility` & `/api/ml/commercial-gap` direct/grouped/unsupported/400 contracts |
| `tests/test_phase3.py` | **7** | `sensitivity_analysis` weight sums (`100.0`), `min_score <= score <= max_score`, `scoring_version`, ISO timestamp, & missing-indicator lists; water infrastructure `proximity_screening` vs. unverified household status; `/api/due-diligence/checklist` 5 statutory Karnataka URLs (`Manual Verification Required`); 14-dataset Data Health registry metadata & status flags; `/api/health` readiness & 422 coordinate/chat context bounds checks; upgraded UrbanLens AI strict numeric grounding across GHS-POP 2025, XGBoost + SHAP, LightGBM Market-Gap, and Valhalla access |
| **Total** | **60** | **60 / 60 tests passing** |

### 8.2 Frontend Type Checking & Production Build

- **TypeScript (`cd frontend && ./node_modules/.bin/tsc --noEmit`):** Exited with code `0` (strict mode enabled, zero type errors).
- **Vite Production Build (`cd frontend && npm run build`):** `vite v7.3.8` transformed `654` modules in `1.38 s`, producing `frontend/dist/index.html` (`0.59 kB`, gzip `0.39 kB`), `frontend/dist/assets/index-C0oNuyx7.css` (`54.67 kB`, gzip `15.52 kB`), and `frontend/dist/assets/index-B7bmXEMW.js` (`1,041.21 kB`, gzip `302.19 kB`).

---

## 9. Limitations, Threats to Validity & Future Work

1. **Static Flood Susceptibility vs. Real-Time Flood Forecasting:** Both deterministic screening (`flood`) and the XGBoost classifier are grounded on `398` undated historical BBMP/KSRSAC flood and low-lying point records where the absence of a point does not imply safety. The XGBoost model captures static terrain, storm-drain proximity, and urbanization (`cell.pop_density`, `pois.n500`, `slope_deg`), excluding precipitation intensity, storm-drain hydraulic capacity, siltation, and real-time meteorological telemetry. Real-time flood forecasting is not implemented.
2. **Copernicus GHS-POP 2025 Built-Up Allocation Bias:** `GHS-POP E2025 R2023A` is a top-down dasymetric estimate allocating sub-national census projections onto satellite-detected built-up volume (`GHS-BUILT-S`). In central business districts with large commercial floorspace or rapid peripheral high-rise construction, residential population can be locally over- or under-allocated relative to leafy residential neighbourhoods. Census 2011 (`198` BBMP wards) is 15 years old and retained strictly for literacy and worker/household ratios; outer GBA wards outside BBMP 2011 lack historical baseline growth and socio-economic ratios until a new official Indian Census is released.
3. **OSM Crowd-Mapping Heterogeneity & `Shopping` Sparsity:** OSM coverage is denser in core Bengaluru than in outer fringes and captures named features only. In particular, `Shopping` (malls and department stores) contains only `172` bundled records (`mean_actual = 0.7465` within 1 km), explaining LightGBM Market-Gap's lower Spatial Block CV performance (`log R² = 0.3450`, `count R² = 0.2293`) compared to dense categories (`Food & drink` `log R² = 0.8270`, `Groceries` `0.7494`, `Healthcare` `0.7165`). Five live-only commercial categories (`Parking`, `Clothing & retail`, `Electronics`, `Salons & beauty`, `Offices`) and road density/arterial frontage require an explicit per-locality Overpass refresh.
4. **Unavailable & Outdated Environmental Layers:** Urban heat (`heat`) has a schema and registry integration slot (`urbanlens/public/heat.json.gz`), but Landsat 8/9 Collection 2 Level-2 or MODIS Land Surface Temperature rasters are not yet bundled (`status = "unavailable"`). Air quality (`aqi`) relies on a single 6–9 Nov 2026 snapshot across 11 stations (`status = "outdated_warning"`), and dated green-cover time series (Sentinel-2 / ESA WorldCover) remain future integration targets.
5. **Structural Indicators vs. Commercial Viability:** Neither the deterministic CSS nor LightGBM Market-Gap models predict revenue, profitability, footfall counts, or commercial demand elasticity; they quantify spatial infrastructure alignment and structural outlet count residuals relative to mapped OSM peers.
6. **Mandatory Legal, Title & Utility Verification:** UrbanLens provides no automated verification of land title, encumbrance, zoning, or municipal utility eligibility. Mapped BWSSB pipeline distance is strictly proximity screening (`"Unverified — requires BWSSB / site confirmation"`). All parcel due diligence requires manual inspection via statutory Karnataka portals: **Bhoomi / Kaveri** (RTC, mutation, encumbrances), **RERA Karnataka**, **BDA Master Plan** (zoning, road widening, lake/nala buffers), **BBMP/GBA e-Aasthi** (Khata/EPID, tax receipts), and **BWSSB** (connection & supply schedule).
7. **External Routing Service Dependency:** Default road-network routing relies on the public FOSSGIS Valhalla server, whose availability and latency vary with network conditions; deploying a local Bengaluru OSM `.pbf` Valhalla container via `URBANLENS_VALHALLA` resolves external rate/network limits while preserving SQLite `route_cache` and strict offline fallback contracts.

---

## 10. Data Sources & Technical References

### 10.1 Geospatial & Civic Datasets

1. **OpenStreetMap Contributors (2026).** *OpenStreetMap Bengaluru Named POIs, Localities, Roads, and Commercial Tags* [Overpass API extract dated 2026-11-12; ODbL 1.0]. https://www.openstreetmap.org/copyright
2. **Office of the Registrar General & Census Commissioner, India (2011).** *Primary Census Abstract (PCA) merged to 198 BBMP Ward Boundaries*, compiled by S. Sen (`suvajit/opendata`, CC BY-SA 3.0). https://github.com/suvajit/opendata/tree/master/BBMP/data
3. **Greater Bengaluru Authority (GBA) & Civic Data Commons (2025).** *GBA 369-Ward Delimitation Boundaries (Five City Corporations)*. https://data.kaun.city/bengaluru/wards/ · https://www.gba.karnataka.gov.in/KnowYourNewCorporation/index.html
4. **Schiavina, M., Freire, S., Carioli, A., & MacManus, K. (2023).** *GHS-POP R2023A — GHS population grid multitemporal (1975–2030), E2025 100 m release*. European Commission, Joint Research Centre (JRC), CC BY 4.0. https://human-settlement.emergency.copernicus.eu/ghs_pop2023.php
5. **European Space Agency (ESA) / Sinergise (2021).** *Copernicus DEM — Global and European Digital Elevation Model (GLO-30, 1 arcsecond / ~30 m)*. Copernicus Data Space Ecosystem, Copernicus DEM Open Licence. https://dataspace.copernicus.eu/explore-data/data-collections/copernicus-contributing-missions/collections-description/COP-DEM
6. **Bruhat Bengaluru Mahanagara Palike (BBMP) & Karnataka State Remote Sensing Applications Centre (KSRSAC).** *Flooding Locations in Bengaluru Urban* and *Primary & Secondary Storm-Water Drain Network*, via OpenCity & Neer Vazhvu. https://data.opencity.in/dataset/flooding-locations-in-bengaluru-urban · https://www.neervazhvu.org/bangalore/flood-risk
7. **Bangalore Water Supply and Sewerage Board (BWSSB).** *BWSSB Water Supply Lines Map of Bengaluru* (simplified vector subset, Public Domain via OpenCity). https://data.opencity.in/dataset/bwssb-water-supply-lines-map-of-bengaluru
8. **Central Pollution Control Board (CPCB) & Karnataka State Pollution Control Board (KSPCB) (2026).** *Bengaluru Air Quality Monitoring Station Feed* (snapshot 2026-11-06 to 2026-11-09), Bengaluru Smart City Open Data Portal. https://www.opendata.benscl.com/wss/getaqidata.htm
9. **U.S. Geological Survey (USGS) / NASA.** *Landsat 8/9 Collection 2 Level-2 Land Surface Temperature / MODIS LST* (documented integration target for `heat`). https://www.usgs.gov/landsat-missions/landsat-collection-2-level-2-science-products

### 10.2 Algorithms & Software Libraries

10. **Karney, C. F. F. (2011).** Transverse Mercator with an accuracy of a few nanometers. *Journal of Geodesy*, 85(8), 475–485.
11. **Pedregosa, F., Varoquaux, G., Gramfort, A., et al. (2011).** Scikit-learn: Machine learning in Python. *Journal of Machine Learning Research*, 12, 2825–2830. (`scikit-learn` v1.10.0)
12. **Liu, F. T., Ting, K. M., & Zhou, Z.-H. (2008).** Isolation Forest. *IEEE International Conference on Data Mining (ICDM)*, 413–422.
13. **Chen, T., & Guestrin, C. (2016).** XGBoost: A scalable tree boosting system. *Proceedings of the 22nd ACM SIGKDD International Conference on Knowledge Discovery and Data Mining*, 785–794. (`xgboost` v3.4.1)
14. **Ke, G., Meng, Q., Finley, T., Wang, T., Chen, W., Ma, W., Ye, Q., & Liu, T.-Y. (2017).** LightGBM: A highly efficient gradient boosting decision tree. *Advances in Neural Information Processing Systems (NeurIPS)*, 30. (`lightgbm` v4.7.0)
15. **Lundberg, S. M., Erion, G., Chen, H., DeGrave, A., Prutkin, J. M., Nair, B., Katz, R., Himmelfarb, J., Bansal, N., & Lee, S.-I. (2020).** From local explanations to global understanding with explainable AI for trees. *Nature Machine Intelligence*, 2(1), 56–67. (`shap` v0.54.1)
16. **Roberts, D. R., Bahn, V., Ciuti, S., Boyce, M. S., Elith, J., Guillera-Arroita, G., Hauenstein, S., Lahoz-Monfort, J. J., Schröder, B., Thuiller, W., Warton, D. I., Wintle, B. A., Hartig, F., & Dormann, C. F. (2017).** Cross-validation strategies for data with temporal, spatial, hierarchical, or phylogenetic structure. *Ecography*, 40(8), 913–929.
17. **Valhalla Routing Engine.** Open-source routing engine over OpenStreetMap road networks (`/route`, `/isochrone`, precision-6 polylines). https://github.com/valhalla/valhalla
18. **FastAPI, SQLAlchemy, Rasterio, ReportLab, React, Leaflet, Recharts.** FastAPI (`v0.168.1`), SQLAlchemy (`v2.1.10`), Rasterio (`v1.5.2`), ReportLab (`v4.5.1`), React (`v19.3.1`), Leaflet (`v1.9.4`), Recharts (`v3.11.3`).
