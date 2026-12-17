# UrbanLens · Urban Decision Intelligence Platform (Bengaluru)

UrbanLens rates residential and commercial locations in Bengaluru on a **0–10 scale**. Every rating explains itself and is risk-adjusted. It is built on OpenStreetMap, Census 2011, BBMP/KSRSAC flood and drain records, BWSSB water lines and CPCB/KSPCB air readings. Nothing in the app is synthetic: when data is missing, the app says so and shows lower data confidence instead of guessing.

## Run in PyCharm

1. Unzip the download and open the **UrbanLens** folder in PyCharm.
2. Select a Python 3.11, 3.12 or 3.13 interpreter, ideally a project virtual environment.
3. In the PyCharm Terminal, install the dependencies:

   ```bash
   python -m pip install -r requirements.txt
   ```

4. Run **app.py** (right-click → Run), or `python app.py`.
5. Open [http://127.0.0.1:8000](http://127.0.0.1:8000).

The frontend is already built, and SQLite is created automatically in `data/`. The first visit to Overview or Grid Intelligence builds the 714-cell city grid (about 10 seconds), which is then cached. The unsupervised ML models are pre-trained in `urbanlens/models/` (rebuild anytime with `python scripts/train_ml.py`, or they auto-train on first request if absent). If port 8000 is busy, run `python -m uvicorn app:app --port 8001`.

Run the tests: `python -m unittest discover -s tests -v` (38 tests).

## What's in the app

| Section | What it does |
|---|---|
| Overview Dashboard | City grid score distribution, best cells, flood screening and dataset health |
| Explore Bengaluru | The original locality explorer, plot-pin assessment, buyer brief, PDF/CSV |
| Residential Intelligence | Residential Suitability Score: 8 weighted parameters, *Why this score?*, risks, precautions, confidence, catchments, PDF |
| Commercial Intelligence | Commercial Suitability Score for 12 business categories with their own weights, competitors, complementary businesses, opportunity indicator, PDF |
| Risk Intelligence | Flood, waterlogging, drainage, air, emergency access and disruption levels (Very Low–Very High), evidence type, risk-adjusted rating, city flood layer |
| What-If Simulator | Hypothetical new facilities, transport, drainage, competitors, catchment growth and more; full re-scoring, before/after, PDF |
| Business Opportunity Finder | Top five business categories at a site, market-gap cells nearby |
| Grid Intelligence | 1 km grid (EPSG:32643) with 10 heatmaps, cell details, neighbour comparison, best cells, CSV/PDF |
| Smart Site Selector | Set importance per factor and get the top five cells with advantages and limitations |
| Location Comparison | 2–5 locations, six comparison modes, radar and bar charts, table, PDF/CSV |
| UrbanLens AI | Questions answered from the analytical APIs, with a template answer when no AI key is set |
| ML Intelligence | Unsupervised ML layer across the 714 grid cells: PCA + KMeans urban archetypes, IsolationForest infrastructure/hazard outlier detection, and NearestNeighbors cosine similarity search |
| Saved Locations | Shortlist with research notes (per account, or per browser) |
| Reports and Analytics | All reports, dataset documentation, trend availability, the original Urban Insights |

## Documentation

- **[docs/METHODOLOGY.md](docs/METHODOLOGY.md)**: features, normalisation, weights, missing-data handling, risk caps, confidence, grid, scenarios, validation.
- **[docs/DATASETS.md](docs/DATASETS.md)**: sources, dates, coverage, limitations, integration points for missing data, database tables.
- **`urbanlens/config/scoring.json`**: every weight, band and threshold. Edit it to change the model; it is validated at start-up.

## Optional settings (environment variables)

Set these in PyCharm under Run → Edit Configurations → Environment variables. See `.env.example`.

| Variable | Purpose |
|---|---|
| `URBANLENS_AI_PROVIDER`, `URBANLENS_AI_API_KEY`, `URBANLENS_AI_MODEL` | Optional language model for UrbanLens AI (`anthropic` or `openai`). Without them, answers come straight from the analytical engine. |
| `URBANLENS_VALHALLA` | Routing server for network catchments (default: FOSSGIS public Valhalla). If unreachable, labelled straight-line buffers are used. |
| `URBANLENS_GRID_M` | Grid cell size in metres (default 1000). |
| `URBANLENS_SCORING_CONFIG` | Path to an alternative scoring config. |
| `DATABASE_URL` | PostgreSQL/PostGIS instead of SQLite (see below). |

## API

Interactive API docs are at [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs). Main routes: `/api/residential/assess`, `/api/commercial/assess`, `/api/business-opportunities`, `/api/grid-intelligence/*`, `/api/risk-analysis`, `/api/catchment`, `/api/scenarios/*`, `/api/recommendations`, `/api/comparison`, `/api/ai-assistant/chat`, `/api/ml/summary`, `/api/ml/cell/{cell_id}`, `/api/ml/point`, `/api/data-quality/*`, `/api/trends`, `/api/saved-locations`, and the original `/api/areas/*`.

## Honest limits

- Distances to facilities are straight-line; only the catchment tool uses road routing.
- Population is Census 2011 (the latest ward-level census available), so fast-growing outer wards are underestimated. Data confidence reflects this.
- Flood screening uses distance to published records. It is not a flood model or forecast.
- Commercial scores are suitability indicators. They do not predict revenue, profit or success.
- Parking, frontage and some competitor types (salons, electronics, clothing, offices) need a live OpenStreetMap refresh of the locality. Until then they show as insufficient data.

## Locality explorer and buyer brief (existing features, unchanged)

- The local catalog includes **2,097 mapped locality records**, **369 GBA wards** and **29 curated starting points**. Overlapping names can refer to a ward, a mapped locality or a starting point. Search the OpenStreetMap service explicitly from **Explore Areas** for other mapped locations, or add a point with coordinates.
- **Facilities** has **25,694 named records across 22 categories** in the bundled OSM extract. It shows published address fields when available, as well as distances, mapped pins and optional contact fields. Use **Find nearby address** to query the surrounding address for places without address fields. These lookups are sourced to a nearby map object and may differ from a venue's own postal address.
- **Flood & drainage** joins published flood and low-lying points within 3 km and mapped drain segments within 1.5 km. It uses straight-line and nearest-segment distances. **Utilities & air** shows mapped BWSSB water lines and dated readings at nearby air-monitoring stations.
- **Plot checklist** links to the issuing authorities for records that depend on the exact survey number or project phase. Review title, approvals, utilities, approach roads and costs. The checklist is saved in the current browser. The first-year cost worksheet uses your inputs.
- **Test your commute** searches a destination and opens driving, walking or transit directions from the study point. The distance shown in UrbanLens is straight line.
- The **buyer PDF** contains a study map, evidence summary, nearest services, flood records, utility and air observations, parcel checklist and the complete facility directory for that point. The **CSV** exports the directory and mapped coordinates for filtering.
- **Compare Localities** compares two to four locations, including your own saved plot pins.

The bundled facilities and civic layers work without live data requests. Map tiles, online search, address lookup, directions and live Overpass refresh require internet access. If the basemap is unavailable, the app still displays an interactive coordinate map. Overpass snapshots are cached locally for 24 hours.

## Sources and coverage

| Dataset | Source and treatment |
| --- | --- |
| Named places and locality points | [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), ODbL. Bengaluru-area Overpass extract dated 12 November 2026 UTC. Includes features with mapped names and tags. Counts can be affected by mapping coverage, tagging, and distinct entries for one site. |
| Wards | [GBA ward lookup](https://www.gba.karnataka.gov.in/KnowYourNewCorporation/index.html) and [Civic Data Commons boundary layer](https://data.kaun.city/bengaluru/wards/), 2025 delimitation. Boundaries simplified for display and study-point screening. |
| Published flood points | [BBMP / KSRSAC via OpenCity](https://data.opencity.in/dataset/flooding-locations-in-bengaluru-urban) with coordinates compiled by [Neer Vazhvu](https://www.neervazhvu.org/bangalore/flood-risk). 398 point records across mapped vulnerability, flood-prone and low-lying layers. These are screening records. |
| Drain segments | [KSRSAC via OpenCity and Neer Vazhvu](https://www.neervazhvu.org/bangalore/flood-risk). Simplified lines from the primary and secondary drainage layers. |
| Water lines | [BWSSB water network maps via OpenCity](https://data.opencity.in/dataset/bwssb-water-supply-lines-map-of-bengaluru), public domain. Simplified line subset from the [water-stress dashboard data conversion](https://github.com/swapnanilsaha-gis/water-stress-dashboard). Mapped proximity does not establish service eligibility, connection or water availability. |
| Population | Census of India 2011 Primary Census Abstract for 198 BBMP wards, merged to ward polygons by [suvajit/opendata](https://github.com/suvajit/opendata/tree/master/BBMP/data), CC BY-SA 3.0. Total 8,443,675. Spread across space by areal weighting. |
| Air quality | CPCB and KSPCB station observations from the [Bengaluru Smart City public feed](https://www.opendata.benscl.com/wss/getaqidata.htm), 6–9 November 2026. Eleven snapshot entries. Readings apply to the monitoring station and timestamp shown. |

The 1.5 km study circle is consistent across the app. It can cross wards or include features without a usable walking route. Informal names, unlisted facilities and some peripheral locations can have partial coverage. Title, parcel boundaries, statutory setbacks, ownership, parcel-level zoning, building approvals, project registration and exact valuation require checks on the relevant authority's records for the specific property.

## Optional development setup

From `frontend/`, use Node.js 22.12+ to run `npm install` and `npm run build` after frontend changes. Use `npm run dev` alongside the running Python API during development. You can point the app to another compatible Overpass provider with `URBANLENS_OVERPASS`. Set `URBANLENS_GEOCODER` or `URBANLENS_REVERSE_GEOCODER` for a compatible self-hosted Nominatim service.

Optional PostgreSQL/PostGIS setup is included in `compose.yaml`. Run `docker compose up -d` and set `DATABASE_URL=postgresql+psycopg://urbanlens:urbanlens_local@127.0.0.1:5432/urbanlens` in the PyCharm run configuration. This uses PostGIS for the radial filter on live facility snapshots. SQLite uses a great-circle distance calculation.

Tests use a temporary database.
