# Dataset documentation

The machine-readable registry is `urbanlens/datasets.py`. It is also stored in the `dataset_metadata` and `data_confidence_metrics` tables, and served at `/api/data-quality/datasets`. No dataset in UrbanLens is synthetic. Where data is missing, the feature is reported as unavailable.

| Key | Dataset | Source and licence | Date | Coverage | Known limitations |
|---|---|---|---|---|---|
| `osm` | Named places, 22 categories, 25,694 records | OpenStreetMap contributors, ODbL | 12 Nov 2026 extract | Bengaluru bounding box | Crowd-mapped and uneven; named features only; hospital/clinic and supermarket/convenience grouped |
| `osm_roads` | Road length, nearest arterial road | Overpass (live) | When refreshed | Locality centres refreshed in your installation | Not bundled; arterial distance measured to the nearest vertex |
| `osm_live` | Parking, clothing, electronics, salon, office tags | Overpass (live) | When refreshed | Refreshed localities only | Named features only |
| `census2011` | Population, households, workers, literate persons for 198 BBMP wards | Census of India 2011 PCA merged to ward polygons, [suvajit/opendata](https://github.com/suvajit/opendata/tree/master/BBMP/data), CC BY-SA 3.0 | 2011 | BBMP 2011 (~712 km²) | 15 years old; areal weighting assumes even density in a ward; outside BBMP 2011 = unavailable |
| `flood` | 398 flood-prone, low-lying and vulnerable points | BBMP / KSRSAC via OpenCity; Neer Vazhvu | Undated | BBMP | No depth, frequency or extent; absence is not safety |
| `drains` | 1,033 primary/secondary drain segments | KSRSAC via OpenCity / Neer Vazhvu | Undated | BBMP | Simplified; no capacity or tertiary drains |
| `water` | 6,926 BWSSB supply-line segments | BWSSB maps via OpenCity, public domain | Undated | Core service area | Proximity ≠ connection or supply |
| `aqi` | 11 station readings | CPCB/KSPCB via Bengaluru Smart City feed | 6–9 Nov 2026 | Station points | One snapshot, not an annual mean |
| `wards` | 369 GBA wards | GBA / Civic Data Commons | 2025 | GBA | Simplified polygons |
| `heat` | Land surface temperature | **Not bundled** | — | — | Integration point below |

The census layer is rebuilt reproducibly with `python scripts/build_census_layer.py path/to/BBMPwards.geojson`. Its total (8,443,675) matches the official BBMP 2011 figure.

The unsupervised ML intelligence bundle (`urbanlens/models/ml_bundle.joblib`) and metrics summary (`urbanlens/models/ml_metrics.json`) over the 714 grid cells are rebuilt reproducibly with `python scripts/train_ml.py`.

## Integration points for missing data

- **Urban heat:** add `urbanlens/public/heat.json.gz` with cell-level land surface temperature (Landsat 8/9 Collection 2 Level-2 ST, or MODIS LST). Then add a `heat.lst` feature in `features.py` and an indicator in `scoring.json`. The registry entry `heat` already exists with `available=False`.
- **Newer population:** load Census 2021/2027 ward tables into `population_indicators` with a new `census_year`, and build a matching `censusYYYY_wards.json.gz`. The trends API will then report change between periods.
- **Dated AQI series:** append readings to `environmental_observations`. Three or more per station are reported as a trend; two as a change between observations.
- **Facility growth:** every *Refresh from OpenStreetMap* adds a row to `snapshot_history`, so establishment counts can be compared over time.
- **Routing:** set `URBANLENS_VALHALLA` to a self-hosted Valhalla server for reliable isochrones.
- **Parking, retail, salons, offices:** refresh a locality from OpenStreetMap. These tags are fetched live and used by the commercial engine for that centre.

## Database tables

Original tables are kept: `localities`, `osm_snapshots`, `accounts`, `sessions`, `urban_problem_reports`, `locality_comparisons` and the evidence tables. New tables are added automatically by `create_all`, and reference data is seeded once per schema version:

`saved_locations`, `user_preferences`, `assessments`, `assessment_factors`, `simulation_scenarios`, `recommendation_results`, `grid_cells`, `business_categories`, `dataset_metadata`, `data_confidence_metrics`, `population_indicators`, `environmental_observations`, `flood_observations`, `snapshot_history`, `schema_version`.

Facilities, wards, flood points and grid features stay in the bundled gzip files and in-memory spatial indexes for speed. The tables above make them queryable and auditable.
