# UrbanLens scoring methodology

Every suitability rating in UrbanLens is on a **0.0–10.0 scale with one decimal place**. All weights, normalisers, thresholds and rating bands live in one file, `urbanlens/config/scoring.json`. Edit it (or point `URBANLENS_SCORING_CONFIG` at a copy) to change the model. The file is validated at start-up: residential weights must sum to 100, every commercial category must weight the same eight parameters to 100, and indicator weights inside each residential parameter must sum to 1.

The model is a **transparent weighted index**. It is not a machine-learning prediction, and nothing in the interface calls it one.

## 1. From raw data to features

`urbanlens/features.py` computes raw indicators at a WGS 84 point:

| Feature | Meaning | Source |
|---|---|---|
| `nearest.<category>` | Straight-line distance (m) to the nearest named place, searched to 8 km | OSM extract |
| `n300/n500/n1000/n1500.<category>` | Count of named places within the radius | OSM extract |
| `pois.n300`, `pois.n500` | Named destinations (excluding bus stops, water bodies, landuse zones) as a footfall proxy | OSM extract |
| `flood.exposure` | Σ record weight × distance decay over published flood records within 1.5 km | BBMP/KSRSAC |
| `drain.buffer_class` | 2 = inside 50 m primary-drain buffer, 1 = inside 35 m secondary buffer, 0 = outside | KSRSAC drains |
| `water.line_m` | Distance to the nearest mapped BWSSB line | BWSSB |
| `air.aqi` | AQI at the nearest CPCB/KSPCB station within 8 km | Smart City feed |
| `pop.r500`, `pop.r1000`, `workers.r1000` | Census 2011 population in a circle (areal weighting) | Census 2011 |
| `pop.density`, `pop.literacy` | Density and literate share of the 2011 ward containing the point | Census 2011 |
| `road.density`, `road.arterial_m` | Only from a live OSM snapshot centred within 50 m | Overpass |

**Distance decay for flood records:** full weight within 300 m, falling linearly to zero at 1,500 m. Record weights: flood-prone locality 1.0, low-lying area 0.8, unnamed vulnerable point 0.6.

**Projection:** areas, grids and catchment populations use WGS 84 / UTM zone 43N (EPSG:32643), implemented in `urbanlens/geo.py`. The tests check it against pyproj to within 1 mm.

**Missing data:** a feature is `None` when the data does not cover the point: outside the 2011 census limit (population), outside GBA (flood, drains, water), no AQI station within 8 km, or a live-only OSM tag without a snapshot. `None` is never converted to zero.

## 2. Normalisation (0–10)

| Type | Formula | Used for |
|---|---|---|
| `decay` | 10 if d ≤ full; 0 if d ≥ zero; linear between | distances |
| `saturate` | 10 × min(1, v / target) | counts, population |
| `exp_penalty` | 10 × e^(−v / scale) | flood exposure, competitor count |
| `range` | linear between best and worst values | AQI, literacy |
| `band` | piecewise linear through [x, score] points | population density |
| `map` | lookup table | drain buffer class |

## 3. Aggregation and missing data

```
parameter score = Σ(indicator weight × indicator score) / Σ(weights of available indicators)
overall score   = Σ(parameter weight × parameter score) / Σ(weights of scored parameters)
data coverage   = Σ(parameter weight × share of its indicator weight with data) / 100
```

A parameter is scored only if at least 50% of its indicator weight has data (`min_parameter_coverage`). Otherwise it is shown as **insufficient data** and its weight is redistributed. Below 60% overall coverage the rating is flagged **provisional**.

**Contribution** of a parameter = effective weight × score. The contributions add up to the overall score; this is what the *Why this score?* chart shows.

## 4. Residential Suitability Score (RSS)

| Parameter | Weight | Indicators |
|---|---:|---|
| Healthcare accessibility | 15% | nearest hospital/clinic, count within 1.5 km, nearest pharmacy |
| Education accessibility | 10% | nearest school/college, count within 1.5 km, nearest childcare |
| Public transport and connectivity | 15% | nearest metro, bus stops within 500 m, nearest rail, road density |
| Environmental quality | 15% | AQI, parks within 1 km, nearest park, water bodies |
| Water and civic infrastructure | 10% | BWSSB line distance, police, fire, public facilities |
| Flood and drainage safety | 20% | flood exposure, drain buffer |
| Essential amenities | 10% | grocery distance and count, banks, food, fuel |
| Population and neighbourhood suitability | 5% | Census 2011 density band, literacy share |

## 5. Commercial Suitability Score (CSS)

Eight parameters: demand (Census residents and workers, footfall proxy, complementary businesses), customer accessibility, competition, connectivity, commercial infrastructure, visibility/frontage, environmental and flood risk, and parking. **Each of the 12 business categories has its own weights**, competitor set, competitor radius, tolerance and people-per-outlet benchmark. For example:

| Category | Demand | Access | Competition | Connectivity | Infra | Visibility | Risk | Parking |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Pharmacy | 25 | 15 | 20 | 10 | 5 | 10 | 10 | 5 |
| Restaurant | 20 | 15 | 15 | 10 | 10 | 15 | 10 | 5 |
| Supermarket | 25 | 10 | 15 | 15 | 10 | 5 | 10 | 10 |
| Office | 15 | 15 | 5 | 30 | 20 | 5 | 5 | 5 |

Competition combines (a) `exp(−competitors / tolerance)` and (b) residents per outlet including the new one, compared with the category benchmark. If any competitor category lacks data (for example, salons are not in the bundled extract), competition is **unscored**, not assumed absent.

**Market opportunity indicator** = demand × (competition / 10) × access gate × risk gate. The gates are min(1, score / 5). It is labelled an analytical indicator, never proven unmet demand. No revenue, profit or customer counts are estimated.

## 6. Risk intelligence and the risk-adjusted rating

| Indicator | Basis | Levels |
|---|---|---|
| Flood susceptibility | Proximity screening (flood-prone records) | exposure < 0.25 / 1 / 2.5 / 4.5 |
| Waterlogging susceptibility | Proximity screening (low-lying and vulnerable points) | same thresholds |
| Drainage vulnerability | Proximity screening (drain buffers) | buffer class |
| Air-quality exposure | Historical observation (single reading) | AQI 50 / 100 / 200 / 300 |
| Urban heat | Unavailable | — |
| Infrastructure accessibility | Proximity screening (hospital, fire station) | distance thresholds |
| Road/transport disruption | Proximity screening (flood points within 500 m) | 1 / 2 / 4 / 7 points |

The **risk-adjusted rating** is min(suitability, cap), where the cap is set by the worst flood, waterlogging or drainage level: Very High → 4.0, High → 6.0, Moderate → 8.5. This stops a serious risk from being averaged away by good amenities. No model-based prediction or validated forecast is used, and the interface says so.

## 7. Data Confidence Score

Each dataset has five components (0–1): completeness, reliability, recency, positional accuracy and spatial coverage. Weights are 0.2, 0.25, 0.2, 0.15 and 0.2. Recency is 0.5^(age / half-life), computed from today's date. Coverage is adjusted per location (census share of the 1 km circle, distance to the AQI station, live snapshot present or not).

```
assessment confidence = 10 × Σ(parameter weight × indicator coverage × dataset confidence) / Σ weights
```

Confidence is always shown **next to**, never merged into, suitability.

## 8. Grid

1 km square cells in EPSG:32643, aligned to multiples of 1,000 m and kept when the centroid falls inside a GBA ward (714 cells). Each cell's features are the point features at its centroid, so a cell score equals the point score there (tested). Cell population is the Census 2011 areal-weighted population inside the square. Why 1 km: it is roughly a 12–15 minute walk, it matches the 500 m–1.5 km counting radii (finer cells would mostly repeat their neighbours), and it does not imply parcel-level precision. `URBANLENS_GRID_M=500` gives a finer grid. Results are cached in `data/grid-*.json.gz` and rebuilt automatically when data or config change.

## 9. What-If simulator

Scenarios change **raw features**, and then the whole model is re-run:

- A new facility sets nearest distance to min(current, new) and adds counts in the radii it falls inside. Saturating normalisers bound the effect.
- Flood reductions combine multiplicatively, 1 − (1 − a)(1 − b), and are capped at 85%. Drain buffers are legal setbacks and are not changed by drainage works.
- Each feature is changed once per scenario set. Repeated distance changes keep the best value rather than adding.
- If a baseline was unavailable (for example, road frontage), the response says the simulation adds a parameter that the original lacked.

All outputs are labelled **HYPOTHETICAL**.

## 10. Smart Site Selector

User importance (0–5) multiplies the configured weights, which are then renormalised to 100. Every grid cell is re-scored. Cells below the coverage threshold or above the maximum risk level are excluded. Results are sorted by risk-adjusted score, and the top five are kept at least 2 km apart.

## 11. Catchments

Network isochrones come from a Valhalla `/isochrone` service (`URBANLENS_VALHALLA`, default FOSSGIS public instance) and are cached. Facilities are counted by point-in-polygon. Population comes from a 200 m raster sample of Census ward densities. If routing fails, the fallback draws circles of the straight-line distance covered at 4.8 km/h walking or 22 km/h driving. These are labelled "straight-line buffer" and explicitly *not travel times*.

## 12. UrbanLens AI

Rule-based intent and entity parsing calls the analytical engines and builds a `facts` object. Without a configured model, the answer is a deterministic template from those facts. With a model (`URBANLENS_AI_PROVIDER`, `URBANLENS_AI_API_KEY`, `URBANLENS_AI_MODEL`), the model may only rephrase the facts. Every number in its reply must appear in the facts, or the template answer is returned instead. API keys come only from environment variables.

## 13. Validation

`tests/test_intelligence.py` checks the method against hand-computed cases. Examples: an ideal feature set scores exactly 10.0; one flood exposure of 2.8 gives a flood parameter of 0.75·10/e + 2.5 and an overall 9.1. Other tests confirm that missing parameters renormalise rather than score zero, a Very High flood level caps 9.4 to 4.0, and combined flood scenarios cap at 85%. They also check UTM against pyproj, that grid cell score equals the point score, that site results are ranked and 2 km apart, the catchment fallback labelling, and that the AI guard rejects invented numbers.

Run `python -m unittest discover -s tests -v`.
