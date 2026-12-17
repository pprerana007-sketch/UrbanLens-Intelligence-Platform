# Dataset documentation

The machine-readable registry is `urbanlens/datasets.py`. It is also stored in the `dataset_metadata` and `data_confidence_metrics` SQLite/Postgres tables, and served at `/api/data-quality/datasets` (powering the **Data Health & Provenance Dashboard** under Reports & Analytics). No dataset in UrbanLens is synthetic. Where data is missing, the feature is reported as unavailable rather than zero.

Every active, historical, warning, and unavailable dataset exposes `name`, `source`, `licence`, `published`, `coverage`, `resolution`, `status` (`active`, `historical_baseline`, `outdated_warning`, `unavailable`), and `limitations`.

| Key | Dataset | Source & licence | Published | Status | Coverage & resolution | Known limitations |
|---|---|---|---|---|---|---|
| `osm` | Named places, 22 categories, 25,694 records | OpenStreetMap contributors via Overpass, ODbL 1.0 | 2026-11-12 | `active` | Bengaluru bbox (12.72–13.23 N, 77.38–77.95 E); point coordinates | Crowd-mapped and uneven; named features only; `Shopping` mall/department-store tags are sparse; hospital/clinic and supermarket/convenience subtypes are grouped |
| `places` | Mapped locality directory, 2,097 records | OpenStreetMap contributors via Overpass, ODbL 1.0 | 2026-11-12 | `active` | Bengaluru bbox; 2,097 locality/suburb/PIN centroids | Crowd-mapped point centroids without parcel/boundary extents |
| `osm_roads` | Road length, nearest arterial road | Overpass (live on demand), ODbL 1.0 | Live on refresh | `active` | Locality centres refreshed in this installation (1.5 km radius) | Not bundled offline; arterial distance measured to the nearest vertex |
| `osm_live` | Parking, clothing, electronics, salon, office tags | Overpass (live on demand), ODbL 1.0 | Live on refresh | `active` | Refreshed localities only; point coordinates | Named features only; not in the bundled offline extract |
| `wards` | 369 GBA wards (2025 delimitation) | GBA / Civic Data Commons | 2025-01-01 | `active` | 369 wards across five corporations; ward polygons | Simplified for display and point-in-polygon screening |
| `census2011` | Census of India 2011 PCA (198 BBMP wards) | Census 2011 merged by [suvajit/opendata](https://github.com/suvajit/opendata/tree/master/BBMP/data), CC BY-SA 3.0 | 2011-03-01 | `historical_baseline` | BBMP 2011 (~712 km²); ward polygons | 15 years old; retained strictly for literacy rate and 2011 worker-participation ratio where coverage >=50%; outside BBMP 2011 = unavailable |
| `ghs_pop_2025` | Copernicus GHS-POP 2025 (100 m, Gridded Estimate — R2023A) | European Commission JRC / Copernicus GHSL, CC BY 4.0 | 2023-05-01 | `active` | Clipped Bengaluru 100 m raster & 369 GBA wards (~13.41M inside GBA) | Top-down dasymetric model allocating census projections via satellite built-up volume (GHS-BUILT-S): local allocation can over/under-estimate commercial/high-rise blocks; does not replace a decennial census for literacy or worker counts |
| `elevation` | Copernicus GLO-30 Digital Elevation Model (30 m) | Copernicus DEM GLO-30 (ESA / Sinergise Open Licence) | 2021-01-01 | `active` | All 714 1 km EPSG:32643 grid cells (from 30 m native DEM) | 1 km cell summary (`elevation_m`, `elevation_min_m`, `slope_deg`, `relative_elevation_m`); does not model sub-cell micro-topography or rainfall |
| `flood` | 398 flood-prone, low-lying and vulnerable points | BBMP / KSRSAC via OpenCity; Neer Vazhvu | Undated | `outdated_warning` | BBMP area; point coordinates | Undated snapshot; no depth, frequency or extent; absence of a record is not safety |
| `drains` | 1,033 primary/secondary storm-water drain segments | KSRSAC via OpenCity / Neer Vazhvu | Undated | `outdated_warning` | BBMP area; simplified polylines | Undated snapshot; simplified; no channel capacity, condition or tertiary drains |
| `water` | 6,926 BWSSB supply-line segments | BWSSB maps via OpenCity, Public domain | 2024-01-01 | `active` | Core BWSSB service area; simplified polylines | Mapped proximity does NOT verify household connection, supply schedule, pressure, or groundwater status |
| `aqi` | 11 station readings | CPCB/KSPCB via Bengaluru Smart City feed | 2026-11-09 | `outdated_warning` | 11 station points (interpolated up to 8 km) | Single 6–9 Nov 2026 snapshot, not an annual mean or live stream (>30 days old) |
| `ml_bundle` | UrbanLens ML Intelligence Bundle (5 models + SHAP) | Trained locally via `scripts/train_ml.py` from bundled layers | Bundled build date | `active` | 714 Bengaluru 1 km grid cells | Exploratory archetypes and static Spatial Block CV models; never alters RSS/CSS scores, does not forecast floods, and does not predict commercial revenue |
| `heat` | Land surface temperature (Urban Heat) | **Not bundled** (target: USGS Landsat 8/9 or MODIS LST) | — | `unavailable` | Unavailable (0 of 714 cells) | Not available in this installation; always reported as unavailable |

## Reproducible build pipelines

- **Census 2011 layer:** `python scripts/build_census_layer.py path/to/BBMPwards.geojson` (total `8,443,675` across 198 wards).
- **Copernicus GHS-POP 2025 layer:** `./.venv/bin/python scripts/build_population_layer.py --geotiff data/raw/bengaluru_ghs_pop_2025.tif --year 2025 --dataset-key ghs_pop_2025 --source "Copernicus GHS-POP E2025 R2023A (100m)" --licence "CC BY 4.0" --published "2023-05-01"` -> generates `ghs_pop_2025_grid.json.gz`, `ghs_pop_2025_wards.json.gz`, and `population_epochs.json.gz` (total `13,405,121` across 369 GBA wards).
- **Copernicus GLO-30 DEM layer:** `./.venv/bin/python scripts/build_elevation_layer.py` -> summarizes 30 m GeoTIFF elevation/slope/relative elevation into `urbanlens/public/elevation.json.gz` (714 cells).
- **ML bundle & metrics:** `./.venv/bin/python scripts/train_ml.py` -> rebuilds `urbanlens/models/ml_bundle.joblib` and `urbanlens/models/ml_metrics.json`.

## Integration points for missing data

- **Urban heat:** add `urbanlens/public/heat.json.gz` with cell-level land surface temperature (Landsat 8/9 Collection 2 Level-2 ST, or MODIS LST), add a `heat.lst` feature in `urbanlens/features.py`, and add an indicator in `urbanlens/config/scoring.json`. The registry entry `heat` already exists with `status="unavailable"` and `available=False`.
- **Newer official census:** load Census 2027 ward tables into `population_indicators` with a new `year`/`dataset_key`, and build a matching ward/grid artifact; `population.py` and `/api/trends` will automatically surface the new epoch and period growth.
- **Dated AQI series:** append readings to `environmental_observations`. Three or more per station are reported as a trend; two as a change between observations.
- **Facility growth:** every *Refresh from OpenStreetMap* adds a row to `snapshot_history`, so establishment counts can be compared over time.
- **Self-hosted routing:** set `URBANLENS_VALHALLA` to a self-hosted Valhalla server for reliable low-latency road routing and isochrones.
- **Parking, retail, salons, offices:** refresh a locality from OpenStreetMap. These tags are fetched live and used by the commercial engine for that centre.

## Database tables

Original tables are kept: `localities`, `osm_snapshots`, `accounts`, `sessions`, `urban_problem_reports`, `locality_comparisons` and the evidence tables. Intelligence platform tables are managed automatically by `create_all` / `_ensure_columns` and seeded once per schema version (`SCHEMA = 6`):

`saved_locations`, `user_preferences`, `assessments`, `assessment_factors`, `simulation_scenarios`, `recommendation_results`, `grid_cells`, `business_categories`, `dataset_metadata`, `data_confidence_metrics`, `population_indicators`, `environmental_observations`, `flood_observations`, `snapshot_history`, `route_cache`, `schema_version`.
