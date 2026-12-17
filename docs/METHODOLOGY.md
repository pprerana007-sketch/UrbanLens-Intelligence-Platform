# UrbanLens scoring and analytical methodology

Every suitability rating in UrbanLens is on a **0.0–10.0 scale with one decimal place**. All weights, normalisers, thresholds and rating bands live in one file, `urbanlens/config/scoring.json` (version `2026.12-1`). Edit it (or point `URBANLENS_SCORING_CONFIG` at a copy) to change the model. The file is validated at start-up: residential weights must sum to 100, every commercial category must weight the same eight parameters to 100, and indicator weights inside each residential parameter must sum to 1.

The suitability score itself is a **transparent deterministic weighted index** (`urbanlens/scoring.py`). Machine learning models (`urbanlens/ml.py`) operate strictly alongside it for exploratory spatial discovery, flood susceptibility screening, and structural commercial market-gap analysis without altering RSS/CSS weights or scores.

## 1. From raw data to features

`urbanlens/features.py` computes raw indicators at a WGS 84 point:

| Feature | Meaning | Source |
|---|---|---|
| `nearest.<category>` | Straight-line distance (m) to the nearest named place, searched to 8 km | OSM extract |
| `n300/n500/n1000/n1500.<category>` | Count of named places within the radius | OSM extract |
| `pois.n300`, `pois.n500` | Named destinations (excluding bus stops, water bodies, landuse zones) as a footfall proxy | OSM extract |
| `flood.exposure` | Σ record weight × distance decay over published flood records within 1.5 km | BBMP/KSRSAC |
| `drain.buffer_class` | 2 = inside 50 m primary-drain buffer, 1 = inside 35 m secondary buffer, 0 = outside | KSRSAC drains |
| `water.line_m` | Distance to the nearest mapped BWSSB water supply line | BWSSB |
| `air.aqi` | AQI at the nearest CPCB/KSPCB station within 8 km | Smart City feed |
| `pop.r500`, `pop.r1000`, `pop.r1500`, `pop.density` | Areal-weighted 2025 population in circle / GBA ward density (fallback to Census 2011 if GHS-POP absent) | Copernicus GHS-POP 2025 (100 m, R2023A) |
| `workers.r1000`, `households.r1000`, `pop.literacy` | Worker/household counts scaled from 2011 participation ratios; literate share where Census 2011 coverage ≥ 50% | Census 2011 |
| `pop.growth_2011_2025`, `pop.growth_cagr_2011_2025` | Matched 1 km spatial-footprint population change (%) and CAGR (%/yr) between 2011 and 2025 | Census 2011 + GHS-POP 2025 |
| `elevation_m`, `elevation_min_m`, `slope_deg`, `relative_elevation_m` | Mean/min surface elevation (m), terrain slope (°), and relative elevation vs 3×3 cell neighbours (m) | Copernicus GLO-30 DEM (30 m) |
| `road.density`, `road.arterial_m` | Only from a live OSM snapshot centred within 50 m | Overpass |

**Distance decay for flood records:** full weight within 300 m, falling linearly to zero at 1,500 m. Record weights: flood-prone locality 1.0, low-lying area 0.8, unnamed vulnerable point 0.6.

**Projection:** areas, grids and catchment populations use WGS 84 / UTM zone 43N (EPSG:32643), implemented in `urbanlens/geo.py`. Tests verify projection accuracy against `pyproj` to within 1 mm.

**Multi-epoch population provenance (`urbanlens/population.py`):** Copernicus GHS-POP 2025 (`gridded_estimate`, R2023A 100 m, published `2023-05-01`, CC BY 4.0) covers all 369 GBA wards (`13,405,121` total) and 714 grid cells. Census 2011 (`official_census`, 198 BBMP wards, `8,443,675` total) is strictly retained for `pop.literacy` and worker-participation ratios. Inter-epoch growth (`2011 → 2025`) is computed strictly on **matched spatial footprints** (intersecting the 1 km circle/cell with the 198-ward BBMP 2011 polygon mask) rather than subtracting mismatched 198 BBMP vs 369 GBA ward boundaries.

**Missing data:** a feature is `None` when the data does not cover the point: outside the 2011 census limit (`workers.r1000`, `pop.literacy`, `pop.growth_2011_2025`), outside the GHS-POP raster bbox, outside GBA (flood, drains, water), no AQI station within 8 km, or a live-only OSM tag without a snapshot. `None` is never converted to zero.

## 2. Normalisation (0–10)

| Type | Formula | Used for |
|---|---|---|
| `decay` | 10 if d ≤ full; 0 if d ≥ zero; linear between | distances |
| `saturate` | 10 × min(1, v / target) | counts, population |
| `exp_penalty` | 10 × e^(−v / scale) | flood exposure, competitor count |
| `range` | linear between best and worst values | AQI, literacy |
| `band` | piecewise linear through [x, score] points | population density |
| `map` | lookup table | drain buffer class |

## 3. Aggregation, missing data, and sensitivity analysis

```
parameter score = Σ(indicator weight × indicator score) / Σ(weights of available indicators)
overall score   = Σ(parameter weight × parameter score) / Σ(weights of scored parameters)
data coverage   = Σ(parameter weight × share of its indicator weight with data) / 100
```

A parameter is scored only if at least 50% of its indicator weight has data (`min_parameter_coverage`). Otherwise it is shown as **insufficient data** and its weight is redistributed. Below 60% overall coverage the rating is flagged **provisional**.

**Contribution** of a parameter = effective weight × score. The contributions add up to the overall score; this is what the *Why this score?* chart shows.

**Scoring Sensitivity & Transparency (`scoring.sensitivity_analysis`):** every Residential and Commercial assessment includes a `sensitivity_analysis` object reporting:
- Configured baseline weights alongside **effective parameter weights** after missing-data renormalization (summing to 100%).
- A **±10% weight sensitivity range** (`min_score`, `max_score`, `max_delta`) computed by perturbing each scored parameter's weight by +10% and −10% one at a time and renormalizing remaining weights to 100%.
- `scoring_version` (from `scoring.json`), `assessed_at` (UTC ISO timestamp), strongest positive indicators (≥ 7.0), strongest negative indicators (< 5.0), and missing indicators—kept cleanly separated from Data Confidence.

## 4. Residential Suitability Score (RSS)

| Parameter | Weight | Indicators |
|---|---:|---|
| Healthcare accessibility | 15% | nearest hospital/clinic, count within 1.5 km, nearest pharmacy |
| Education accessibility | 10% | nearest school/college, count within 1.5 km, nearest childcare |
| Public transport and connectivity | 15% | nearest metro, bus stops within 500 m, nearest rail, road density |
| Environmental quality | 15% | AQI, parks within 1 km, nearest park, water bodies |
| Water and civic infrastructure | 10% | nearest mapped BWSSB line, police, fire, public facilities |
| Flood and drainage safety | 20% | flood exposure, drain buffer |
| Essential amenities | 10% | grocery distance and count, banks, food, fuel |
| Population and neighbourhood suitability | 5% | GHS-POP 2025 density band, Census 2011 literacy share |

**Water Infrastructure Honesty:** mapped BWSSB line distance is strictly labelled `proximity_screening`. Actual household water connection, supply schedule, and groundwater status are always reported as `"Unverified — requires BWSSB / site confirmation"`.

## 5. Commercial Suitability Score (CSS)

Eight parameters: demand (GHS-POP 2025 residents, 2011-scaled workers, footfall proxy, complementary businesses), customer accessibility, competition, connectivity, commercial infrastructure, visibility/frontage, environmental and flood risk, and parking. **Each of the 12 business categories has its own weights**, competitor set, competitor radius, tolerance and people-per-outlet benchmark.

**Market opportunity indicator** = demand × (competition / 10) × access gate × risk gate. The gates are min(1, score / 5). It is labelled an analytical indicator, never proven unmet demand. No revenue, profit or customer counts are estimated.

## 6. Risk intelligence and the risk-adjusted rating

| Indicator | Basis | Levels |
|---|---|---|
| Flood susceptibility (screening) | Proximity screening (BBMP/KSRSAC flood-prone records) | exposure < 0.25 / 1 / 2.5 / 4.5 |
| Waterlogging susceptibility | Proximity screening (low-lying and vulnerable points) | same thresholds |
| Drainage vulnerability | Proximity screening (drain buffers) | buffer class |
| Air-quality exposure | Historical observation (single Nov 2026 snapshot) | AQI 50 / 100 / 200 / 300 |
| Urban heat | Unavailable (Landsat/MODIS LST not bundled) | — |
| Infrastructure accessibility | Proximity screening (hospital, fire station) | distance thresholds |
| Road/transport disruption | Proximity screening (flood points within 500 m) | 1 / 2 / 4 / 7 points |

The **risk-adjusted rating** is min(suitability, cap), where the cap is set by the worst flood, waterlogging or drainage level: Very High → 4.0, High → 6.0, Moderate → 8.5. Deterministic risk caps do not use ML predictions, and no real-time flood forecast is implemented.

## 7. Data Confidence Score & Data Health

Each dataset has five components (0–1): completeness, reliability, recency, positional accuracy and spatial coverage. Weights are 0.2, 0.25, 0.2, 0.15 and 0.2. Recency is 0.5^(age / half-life), computed from today's date. Coverage is adjusted per location.

```
assessment confidence = 10 × Σ(parameter weight × indicator coverage × dataset confidence) / Σ weights
```

Confidence is always shown **next to**, never merged into, suitability. The Data Health dashboard (`/api/data-quality/datasets`) exposes full provenance (`name`, `source`, `licence`, `published`, `coverage`, `resolution`, `status`, `limitations`) for all 14 datasets, explicitly flagging `census2011` (`historical_baseline`), undated/stale `flood`, `drains`, and `aqi` (`outdated_warning`), and unbundled `heat` (`unavailable`).

## 8. Grid (1 km EPSG:32643)

1 km square cells in EPSG:32643, aligned to multiples of 1,000 m and kept when the centroid falls inside a GBA ward (**714 cells**). Each cell's features are the point features at its centroid, plus areal-weighted GHS-POP 2025 population, matched 2011→2025 growth, and Copernicus GLO-30 terrain summaries (`elevation_m`, `elevation_min_m`, `slope_deg`, `relative_elevation_m`). Results are cached in `data/grid-*.json.gz` and rebuilt automatically when data or config change.

## 9. What-If simulator, Smart Site Selector, and Due Diligence

- **What-If simulator (`urbanlens/scenarios.py`):** changes raw features and re-runs the full scoring model; flood reductions combine multiplicatively and cap at 85%. All outputs are labelled **HYPOTHETICAL**.
- **Smart Site Selector (`urbanlens/intel.py`):** user importance (0–5) multiplies configured weights, renormalised to 100; ranks eligible cells ≥ 2 km apart.
- **Parcel Due-Diligence Checklist (`GET /api/due-diligence/checklist`):** read-only checklist marking `"Manual Verification Required"` with direct links to Bhoomi, RERA Karnataka, BDA Master Plan, BBMP/GBA e-Aasthi, and BWSSB—explicitly stating that UrbanLens does not verify legal title or approvals.

## 10. Road-Network Routing & Catchments (`urbanlens/routing.py`, `urbanlens/catchment.py`)

Unified Valhalla integration (`URBANLENS_VALHALLA`, default FOSSGIS `https://valhalla1.openstreetmap.de`) supports `walk`, `drive`, and `bicycle` point-to-point routing (`/api/routing/route`), nearest-access multi-facility routing (`/api/routing/nearest-access`), and 5/10/15/20/30-min isochrones (`/api/routing/isochrones`, `/api/catchment`). Successful network responses are cached in SQLite `route_cache` so repeated queries stay instant and offline-resilient. When Valhalla is unreachable and uncached, UrbanLens falls back to clearly labelled **`straight_line_fallback`** (`confidence_reduced=True`, `road_distance_m=None`, `travel_time_min=None`)—never presenting straight-line approximations as road travel times.

## 11. UrbanLens AI (`urbanlens/assistant.py`)

Rule-based intent and entity parsing calls the analytical engines and builds a grounded `facts` dictionary covering RSS/CSS ratings, `sensitivity_analysis`, Copernicus GHS-POP 2025 population & 2011→2025 growth (explicitly distinguished from Census 2011), ML archetypes/outliers, XGBoost Flood Susceptibility + SHAP (explicitly distinguished from historical BBMP flood evidence), LightGBM Market-Gap (where supported), and Valhalla vs straight-line fallback routing status. Without an external LLM key, a deterministic template builds the reply strictly from `facts`. With an LLM configured (`URBANLENS_AI_PROVIDER`, `URBANLENS_AI_API_KEY`, `URBANLENS_AI_MODEL`), every numeric token in the reply is verified against `facts` (`assistant.grounded`) or rejected in favour of the deterministic template.

## 12. Machine Learning Intelligence Layer (`urbanlens/ml.py`, `scripts/train_ml.py`)

UrbanLens trains five reproducible ML models over the **714 Bengaluru 1 km grid cells**, persisted in `urbanlens/models/ml_bundle.joblib` and `urbanlens/models/ml_metrics.json`:

### Unsupervised Models (49 standardized grid indicators; median-imputed inside scikit-learn Pipeline)

1. **Urban Archetype Clustering (`PCA(n_components=3)` + `KMeans`)**:
   - `pca_variance_explained = 0.5068` (50.68%)
   - Silhouette across `k ∈ {3, 4, 5, 6}`: `k=3: 0.3543`, **`k=4: 0.3687` (selected)**, `k=5: 0.3285`, `k=6: 0.2988`
   - Archetypes: **Peripheral Developing Fringe** (`231` cells), **Transit-Rich Commercial Core** (`91` cells), **Flood-Prone Dense Urban Belt** (`130` cells), **Green Established Residential** (`262` cells).
2. **Infrastructure & Hazard Outlier Detection (`IsolationForest(contamination=0.05, random_state=42)`)**:
   - Flags **36 cells** (`5.04%` outlier rate) with `-decision_function` anomaly scores and top standardized `σ` deviation drivers.
3. **Similar Bengaluru Areas (`NearestNeighbors(n_neighbors=6, metric="cosine")`)**:
   - Returns top 5 non-self peer cells ranked by cosine similarity.

### Supervised Models (5-fold Spatial Block CV via `GroupKFold` over 41 `5 km × 5 km` blocks + TreeSHAP)

4. **Flood Susceptibility (`XGBClassifier`, `n_estimators=150`, `max_depth=3`, `learning_rate=0.05`, `scale_pos_weight=0.2081`)**:
   - **Strict anti-leakage allowlist (11 features):** `elevation_m`, `elevation_min_m`, `slope_deg`, `relative_elevation_m`, `drain.primary_m`, `drain.secondary_m`, `drain.buffer_class`, `nearest.Water bodies`, `cell.pop_density`, `pois.n500`, `score.business_density`. Programmatically blocks all `flood.*`, `flood_records`, `risk.flood_level`, and composite score columns.
   - **Class balance:** `n_pos = 591` (cells with published flood records or `flood_prone_exposure >= 0.5`), `n_neg = 123` (`base_rate = 0.8277`).
   - **Spatial Block CV OOF Metrics:** **ROC-AUC = `0.7656`**, **PR-AUC = `0.9384`**, **Brier Score = `0.1686`**.
   - **Bands across 714 cells:** Low `91`, Moderate `123`, Elevated `146`, High `354`.
   - **Top mean |SHAP| drivers:** `cell.pop_density` (`0.703`), `pois.n500` (`0.6641`), `slope_deg` (`0.2672`), `drain.primary_m` (`0.2182`), `nearest.Water bodies` (`0.1551`), `elevation_min_m` (`0.1435`).
   - **Limitation:** models static spatial susceptibility against historical BBMP/KSRSAC locations; excludes rainfall intensity, storm-drain capacity, and weather—real-time flood forecasting is not implemented.

5. **Commercial Market-Gap (`LGBMRegressor` on `log1p(n1000.<category>)`, 20 features per category)**:
   - **Strict anti-leakage:** programmatically forbids target category counts/distances, `pois.n300/n500`, and all `score.*` columns. Out-of-fold residual gap `expected - actual` and standardized `residual_z` classify `Underserved Opportunity` (`z >= 0.5`), `Balanced Market`, and `Saturated` (`z <= -0.5`).
   - **Spatial Block CV OOF Metrics (`ml_metrics.json`):**
     - **Food & drink** (direct for `restaurant`): log R² **`0.827`**, count R² `0.7091`, count MAE **`10.51`** (`mean_actual = 26.21`, `mean_expected = 22.66`); top SHAP: `n1000.Banks & ATMs` (`0.5909`), `n1000.Fitness` (`0.2089`), `n1000.Groceries` (`0.1774`).
     - **Healthcare** (direct for `healthcare`): log R² **`0.7165`**, count R² `0.6957`, count MAE **`4.02`** (`mean_actual = 9.43`, `mean_expected = 8.23`); top SHAP: `n1000.Groceries` (`0.3311`), `n1000.Banks & ATMs` (`0.2073`).
     - **Groceries** (direct for `grocery`, grouped proxy for `supermarket`): log R² **`0.7494`**, count R² `0.7331`, count MAE **`2.17`** (`mean_actual = 5.51`, `mean_expected = 5.05`); top SHAP: `n1000.Pharmacies` (`0.2864`), `n1000.Banks & ATMs` (`0.2523`).
     - **Shopping** (partial proxy for `retail`): log R² **`0.345`**, count R² `0.2293`, count MAE **`0.64`** (`mean_actual = 0.75`, `mean_expected = 0.59`); lower R² reflects OSM mall/department-store tag sparsity.
   - Categories without trained proxies (`pharmacy`, `education`, `office`, `fitness`, `electronics`, `salon`, `other`) transparently return `supported: false`. Market-gap outputs are structural indicators only—never revenue, profit, or guaranteed demand forecasts.

## 13. Validation

Run `./.venv/bin/python -m unittest discover -s tests -v` (**60 passing tests**):
- `tests/test_app.py`: app shell, catalog, public records, live Overpass snapshot handling, accounts, reports.
- `tests/test_intelligence.py`: hand-computed scoring/normalisation checks, missing-data renormalization, risk caps, UTM vs `pyproj`, grid-equals-point consistency, catchment fallbacks, AI grounding guard.
- `tests/test_ml.py`: lazy auto-training, cluster silhouette bounds, ~5% outlier rate, cosine similarity, `/api/ml/*` schemas.
- `tests/test_phase1.py`: Valhalla polyline6, SQLite route caching, offline fallback, GeoTIFF ingestion & matched-footprint growth math, Grid/ML alignment.
- `tests/test_phase2.py`: GHS-POP 2025 369-ward coverage, Copernicus GLO-30 elevation bounds, programmatic anti-leakage assertions, Spatial Block CV & SHAP metrics, `/api/ml/flood-susceptibility` & `/api/ml/commercial-gap`.
- `tests/test_phase3.py`: ±10% scoring sensitivity bounds & weight sums, water infrastructure honesty, `/api/due-diligence/checklist` official portals, Data Health registry provenance, upgraded UrbanLens AI strict grounding, `/api/health`, and route bounds validation.
