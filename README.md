# UrbanLens · Urban Decision Intelligence Platform (Bengaluru)

UrbanLens rates residential and commercial locations in Bengaluru on a **0–10 scale**. Every rating explains itself, quantifies ±10% scoring weight sensitivity, and is risk-adjusted. It integrates OpenStreetMap named places and locality records, **Copernicus GHS-POP 2025 (100 m)** + **Census 2011** multi-epoch demographics, **Copernicus GLO-30 DEM (30 m)** terrain, BBMP/KSRSAC flood and storm-drain records, BWSSB water supply lines, CPCB/KSPCB air-quality station readings, **Valhalla road-network routing**, and **five reproducible ML models** (3 unsupervised + 2 supervised Spatial Block CV models with SHAP explanations). Nothing in the app is synthetic: when data is missing or unverified, UrbanLens says so explicitly and lowers Data Confidence instead of guessing.

## Run locally

1. Open the **UrbanLens** folder in your editor or terminal.
2. Create or select a Python 3.11–3.13 virtual environment (e.g. `.venv`).
3. Install dependencies:

   ```bash
   python -m pip install -r requirements.txt
   ```

4. Run **app.py**, or `./.venv/bin/python -m uvicorn app:app --port 8000`.
5. Open [http://127.0.0.1:8000](http://127.0.0.1:8000).

The frontend is prebuilt in `frontend/dist/`, and SQLite is initialized automatically in `data/`. The first visit to Overview or Grid Intelligence builds the 714-cell city grid (about 10 seconds), which is cached. All five ML models are pre-trained in `urbanlens/models/` (rebuild anytime with `./.venv/bin/python scripts/train_ml.py`, or they auto-train on first request if absent). If port 8000 is busy, run `python -m uvicorn app:app --port 8001`.

Run the full test suite: `./.venv/bin/python -m unittest discover -s tests -v` (**60 tests**).

## What's in the app

| Section | What it does |
|---|---|
| Overview Dashboard | 714-cell grid score distribution, best cells, flood screening, and dataset health status |
| Explore Bengaluru | Locality explorer (2,097 mapped localities + 369 GBA wards), plot-pin assessment, buyer brief, road routes, PDF/CSV |
| Residential Intelligence | Residential Suitability Score (8 weighted parameters), *Why this score?*, expandable **Scoring Transparency & Sensitivity**, Population Context (GHS-POP 2025 + Census 2011), ML Context, XGBoost Flood Susceptibility, **Water Infrastructure Honesty**, **Property Due-Diligence Checklist**, precautions, road routes, confidence, catchments, PDF |
| Commercial Intelligence | Commercial Suitability Score across 12 business categories with category-specific weights, competitors, complementary businesses, LightGBM ML Market-Gap (+ SHAP), **Scoring Transparency & Sensitivity**, **Property Due-Diligence Checklist**, PDF |
| Risk Intelligence | Flood, waterlogging, drainage, air, emergency access and disruption screening (Very Low–Very High), **XGBoost Flood Susceptibility (+ SHAP)** kept strictly separate from historical BBMP evidence, **Water Infrastructure Honesty**, risk-adjusted rating |
| What-If Simulator | Hypothetical new facilities, transport, drainage, competitors, catchment growth and more; full re-scoring, before/after, PDF |
| Business Opportunity Finder | Top five business categories at a site, market-gap cells nearby |
| Grid Intelligence | 1 km grid (EPSG:32643, 714 cells) with 11 heatmaps (including GHS-POP 2025 & ML Flood Susceptibility) + ML Archetype layer, outlier pins, Copernicus GLO-30 terrain, Valhalla cell routing, neighbour comparison, CSV/PDF |
| Smart Site Selector | Set importance per factor (0–5) and get the top five cells (≥ 2 km apart) with advantages and limitations |
| Location Comparison | 2–5 locations, six comparison modes, radar and bar charts, table, PDF/CSV |
| UrbanLens AI | Fact-grounded answers wired to RSS/CSS, GHS-POP 2025 vs Census 2011 growth, PCA+KMeans archetypes, IsolationForest outliers, XGBoost flood susceptibility + SHAP, LightGBM market-gap, and Valhalla/fallback routing; 100% functional offline template + strict numeric guard when an external LLM is configured |
| ML Intelligence | Unsupervised + supervised ML explorer across 714 grid cells: PCA+KMeans archetypes, IsolationForest outliers, NearestNeighbors cosine similarity, XGBoost Flood Susceptibility (`ROC-AUC 0.7656`), LightGBM Market-Gap (4 categories) |
| Saved Locations | Shortlist with research notes (per account, or per browser) |
| Reports and Analytics | PDF/CSV downloads, **Data Health & Provenance Dashboard** (active, historical, warning, and unavailable datasets), time-based trend audit |

## Documentation

- **[docs/METHODOLOGY.md](docs/METHODOLOGY.md)**: features, normalisation, weights, ±10% sensitivity analysis, missing-data handling, risk caps, confidence, multi-epoch GHS-POP 2025 + Census 2011 pipeline, Copernicus GLO-30 DEM, Valhalla routing, all 5 ML models (Spatial Block CV + SHAP metrics), and test validation.
- **[docs/DATASETS.md](docs/DATASETS.md)**: provenance, licences, resolution, status, caveats, integration points for missing data, and database tables (`SCHEMA = 6`).
- **`urbanlens/config/scoring.json`**: every weight, band and threshold (validated at start-up).

## Optional settings (environment variables)

| Variable | Purpose |
|---|---|
| `URBANLENS_AI_PROVIDER`, `URBANLENS_AI_API_KEY`, `URBANLENS_AI_MODEL` | Optional language model for UrbanLens AI (`anthropic` or `openai`). Without them, answers come deterministically from the analytical engine. |
| `URBANLENS_VALHALLA` | Routing server for `/api/routing/*` and `/api/catchment` (default: FOSSGIS public Valhalla). Cached in SQLite `route_cache`; falls back to labelled straight-line distances when unreachable. |
| `URBANLENS_GRID_M` | Grid cell size in metres (default `1000`). |
| `URBANLENS_SCORING_CONFIG` | Path to an alternative scoring config. |
| `DATABASE_URL` | PostgreSQL/PostGIS instead of SQLite. |

## API

Interactive API docs are at [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs). Main routes:
- Health & config: `/api/health`, `/api/config/scoring`, `/api/overview`
- Assessments & risk: `/api/residential/assess`, `/api/commercial/assess`, `/api/risk-analysis`, `/api/due-diligence/checklist`
- Routing & catchments: `/api/routing/route`, `/api/routing/nearest-access`, `/api/routing/isochrones`, `/api/catchment`
- Grid, discovery & simulation: `/api/business-opportunities`, `/api/grid-intelligence/*`, `/api/recommendations`, `/api/scenarios/*`, `/api/comparison`
- ML Intelligence: `/api/ml/summary`, `/api/ml/cells`, `/api/ml/cell/{cell_id}`, `/api/ml/point`, `/api/ml/flood-susceptibility`, `/api/ml/commercial-gap`
- AI, data health & user workspace: `/api/ai-assistant/chat`, `/api/ai-assistant/status`, `/api/data-quality`, `/api/data-quality/datasets`, `/api/trends`, `/api/saved-locations`, and `/api/areas/*`.

## Honest limits

- **No real-time flood forecasting:** flood screening uses undated BBMP/KSRSAC point records and static XGBoost Spatial Block CV susceptibility over terrain, drains, and urbanization; rainfall intensity, storm-drain capacity, and temporal weather are excluded.
- **No Urban Heat raster yet:** Landsat 8/9 or MODIS Land Surface Temperature (`heat`) is not bundled and is always reported as `unavailable`.
- **No automated legal or utility verification API:** Bhoomi, RERA Karnataka, BDA Master Plan, BBMP/GBA e-Aasthi, and BWSSB require manual verification with the issuing authority. Mapped BWSSB pipeline proximity does not verify a household connection, supply schedule, or groundwater status.
- **Population caveats:** Copernicus GHS-POP 2025 is a 100 m top-down dasymetric gridded estimate (`R2023A`) that allocates population using satellite-detected built-up volume, which can diverge locally in commercial or high-rise blocks. Census 2011 is 15 years old and retained strictly for literacy rates and worker-participation ratios inside BBMP 2011 limits.
- **OSM coverage & live-only tags:** `Shopping` (malls/department stores) is sparsely tagged in the bundled OSM extract (`mean_actual = 0.75` within 1 km; LightGBM log R² `0.345`), and `Parking`, `Clothing & retail`, `Electronics`, `Salons & beauty`, and `Offices` require a live Overpass refresh.
- **Commercial scores & routing fallback:** Commercial suitability and LightGBM Market-Gap are structural indicators, never revenue or profit predictions. When Valhalla is unreachable and uncached, straight-line fallbacks set `travel_time_min = null`.

## Sources and coverage

| Dataset | Source and treatment |
|---|---|
| Named places & locality points | [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), ODbL 1.0. Bengaluru Overpass extract dated 12 Nov 2026 (`25,694` named POIs across 22 groups; `2,097` locality centroids). |
| Wards | [GBA ward lookup](https://www.gba.karnataka.gov.in/KnowYourNewCorporation/index.html) and [Civic Data Commons boundary layer](https://data.kaun.city/bengaluru/wards/), 2025 delimitation (`369` wards across 5 corporations). |
| Population (2025 + 2011) | [Copernicus GHS-POP 2025 R2023A (100 m)](https://human-settlement.emergency.copernicus.eu/ghs_pop2023.php), CC BY 4.0 (`13,405,121` across 369 GBA wards), paired with [Census 2011 PCA](https://github.com/suvajit/opendata/tree/master/BBMP/data), CC BY-SA 3.0 (`8,443,675` across 198 BBMP wards) on matched 1 km footprints. |
| Terrain / Elevation | [Copernicus DEM GLO-30 (30 m)](https://dataspace.copernicus.eu/explore-data/data-collections/copernicus-contributing-missions/collections-description/COP-DEM), summarized to 714 1 km UTM cells. |
| Published flood & drain layers | [BBMP / KSRSAC via OpenCity](https://data.opencity.in/dataset/flooding-locations-in-bengaluru-urban) and [Neer Vazhvu](https://www.neervazhvu.org/bangalore/flood-risk): `398` undated flood points and `1,033` simplified storm-drain segments (`outdated_warning`). |
| Water lines | [BWSSB water network maps via OpenCity](https://data.opencity.in/dataset/bwssb-water-supply-lines-map-of-bengaluru), public domain (`6,926` simplified segments). Proximity ≠ connection. |
| Air quality | CPCB and KSPCB station readings from the [Bengaluru Smart City public feed](https://www.opendata.benscl.com/wss/getaqidata.htm), 6–9 Nov 2026 (`11` snapshot stations; `outdated_warning`). |

## Optional development setup

From `frontend/`, use Node.js 22.12+ to run `npm install` and `./node_modules/.bin/tsc --noEmit && npm run build` after frontend changes. Use `npm run dev` alongside the running Python API during development. Set `URBANLENS_OVERPASS`, `URBANLENS_GEOCODER`, or `URBANLENS_REVERSE_GEOCODER` for self-hosted Overpass/Nominatim endpoints. Optional PostgreSQL/PostGIS setup is included in `compose.yaml`.
