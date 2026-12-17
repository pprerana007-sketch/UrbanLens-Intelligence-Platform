"""FastAPI routes for the intelligence platform (mounted by app.py)."""
from __future__ import annotations

import logging
import secrets
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from . import assistant, catchment, datasets, db, grid, intel, ml, reports, risk, scenarios, scoring
from .assessment import assess_point
from .config import CONFIG
from .features import point_features, snapshot_live

log = logging.getLogger("urbanlens")
router = APIRouter(prefix="/api")
Kind = Literal["residential", "commercial"]
LAT = dict(ge=12.72, le=13.23)
LON = dict(ge=77.38, le=77.95)
CATS = list(CONFIG["commercial"]["categories"])


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def check_category(category):
    if category not in CONFIG["commercial"]["categories"]:
        raise HTTPException(422, f"Unknown business category. Choose one of: {', '.join(CATS)}")
    return category


def run_assessment(lat, lon, kind, category="other", name=None, record=True):
    with db.engine.begin() as c:
        live = snapshot_live(c, lat, lon)
        a = assess_point(lat, lon, kind, category, live=live, name=name)
        if record:
            aid = c.execute(db.assessments.insert().values(
                kind=kind, category=category if kind == "commercial" else None, lat=lat, lon=lon, name=name,
                score=a["score"], risk_adjusted=a["risk_adjusted"]["score"], confidence=a["confidence"]["score"],
                coverage=a["result"]["coverage"], config_version=CONFIG["version"], created=now())).inserted_primary_key[0]
            c.execute(db.assessment_factors.insert(), [dict(assessment=aid, parameter=p["key"], weight=p["weight"],
                      score=p["score"], contribution=p["contribution"], coverage=p["coverage"])
                      for p in a["result"]["parameters"]])
            a["assessment_id"] = aid
    return a


def pdf(content, name):
    return Response(content, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{name}"'})


def csv_response(text, name):
    return Response(text, media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="{name}"'})


# ---------- configuration and overview ----------------------------------------------

@router.get("/config/scoring")
def scoring_config():
    return dict(version=CONFIG["version"], bands=CONFIG["bands"], scale=CONFIG["scale"],
                residential=[dict(key=p["key"], name=p["name"], weight=p["weight"]) for p in CONFIG["residential"]["parameters"]],
                commercial=[dict(key=p["key"], name=p["name"]) for p in CONFIG["commercial"]["parameters"]],
                categories=[dict(key=k, name=v["name"], weights=v["weights"], competitors=v.get("competitors", []),
                                 complementary=v.get("complementary", []), notes=v.get("notes"))
                            for k, v in CONFIG["commercial"]["categories"].items()],
                risk_levels=CONFIG["risk"]["levels"], score_caps={k: v for k, v in CONFIG["risk"]["score_caps"].items() if not k.startswith("_")},
                scenario_types=scenarios.TYPES, grid_layers=grid.LAYERS, grid_cell_m=grid.CELL)


@router.get("/overview")
def overview():
    rows = grid.scored("pharmacy")
    res = [r["residential_adjusted"] for r in rows if r["residential_adjusted"] is not None]
    from sqlalchemy import func
    with db.engine.connect() as c:
        n_assess = c.scalar(select(func.count()).select_from(db.assessments))
        n_saved = c.scalar(select(func.count()).select_from(db.saved_locations))
    levels = {}
    for r in rows:
        levels[r["flood_level"] or "Unavailable"] = levels.get(r["flood_level"] or "Unavailable", 0) + 1
    hist = [0] * 10
    for v in res:
        hist[min(9, int(v))] += 1
    return dict(cells=len(rows), cell_m=grid.CELL, mean_residential=round(sum(res) / len(res), 1) if res else None,
                residential_histogram=[dict(range=f"{i}-{i + 1}", cells=n) for i, n in enumerate(hist)],
                flood_levels=levels, best_residential=grid.best("residential_adjusted", limit=5),
                best_opportunity_pharmacy=grid.best("opportunity", "pharmacy", 5),
                assessments_run=n_assess, saved_locations=n_saved,
                datasets=[dict(key=d["key"], name=d["name"], confidence=d["confidence"]["score"], updated=d["updated"],
                               available=d["available"]) for d in datasets.describe()])


# ---------- residential / commercial / risk --------------------------------------

@router.get("/residential/assess")
def residential(lat: float = Query(**LAT), lon: float = Query(**LON), name: str | None = Query(None, max_length=100)):
    return run_assessment(lat, lon, "residential", name=name)


@router.get("/residential/report.pdf")
def residential_pdf(lat: float = Query(**LAT), lon: float = Query(**LON), name: str | None = Query(None, max_length=100)):
    return pdf(reports.assessment_pdf(run_assessment(lat, lon, "residential", name=name, record=False)),
               "UrbanLens-residential.pdf")


@router.get("/commercial/categories")
def categories():
    return scoring_config()["categories"]


@router.get("/commercial/assess")
def commercial(lat: float = Query(**LAT), lon: float = Query(**LON), category: str = "pharmacy",
               name: str | None = Query(None, max_length=100)):
    return run_assessment(lat, lon, "commercial", check_category(category), name)


@router.get("/commercial/report.pdf")
def commercial_pdf(lat: float = Query(**LAT), lon: float = Query(**LON), category: str = "pharmacy",
                   name: str | None = Query(None, max_length=100)):
    a = run_assessment(lat, lon, "commercial", check_category(category), name, record=False)
    return pdf(reports.assessment_pdf(a), f"UrbanLens-commercial-{category}.pdf")


@router.get("/risk-analysis")
def risk_analysis(lat: float = Query(**LAT), lon: float = Query(**LON)):
    with db.engine.connect() as c:
        live = snapshot_live(c, lat, lon)
    f, ev = point_features(lat, lon, live)
    rk = risk.assess(f, ev)
    res = scoring.residential(f)
    return dict(risk=rk, residential=res["score"], risk_adjusted=risk.adjust(res["score"], rk),
                flood_records=ev["flood"][:40], air=ev["air"], ward=ev["ward"],
                evidence_types=datasets.EVIDENCE_TYPES, caps=CONFIG["risk"]["score_caps"])


@router.get("/catchment")
def catchment_api(lat: float = Query(**LAT), lon: float = Query(**LON), kind: Kind = "residential"):
    return catchment.catchments(lat, lon, kind)


# ---------- opportunities, grid, recommendations ------------------------------

@router.get("/business-opportunities")
def opportunities(lat: float = Query(**LAT), lon: float = Query(**LON)):
    with db.engine.connect() as c:
        live = snapshot_live(c, lat, lon)
    o = intel.opportunities(lat, lon, live)
    best = o["top"][0]["category"] if o["top"] else "pharmacy"
    o["zones"] = [r for r in grid.best("opportunity", best, 60)
                  if abs(r["lat"] - lat) < 0.06 and abs(r["lon"] - lon) < 0.06][:8]
    o["zone_category"] = best
    return o


@router.get("/business-opportunities/report.pdf")
def opportunities_pdf(lat: float = Query(**LAT), lon: float = Query(**LON), name: str = Query("Selected location", max_length=100)):
    return pdf(reports.opportunity_pdf(name, intel.opportunities(lat, lon)), "UrbanLens-opportunities.pdf")


@router.get("/grid-intelligence/layer")
def grid_layer(name: str = "residential", category: str = "pharmacy"):
    try:
        return grid.layer(name, check_category(category))
    except KeyError as err:
        raise HTTPException(422, f"Unknown layer. Choose one of: {', '.join(grid.LAYERS)}") from err


@router.get("/grid-intelligence/cell/{cell_id}")
def grid_cell(cell_id: str, category: str = "pharmacy"):
    d = grid.cell_detail(cell_id, check_category(category))
    if not d:
        raise HTTPException(404, "Grid cell not found")
    return d


@router.get("/grid-intelligence/best")
def grid_best(field: str = "residential_adjusted", category: str = "pharmacy", limit: int = Query(10, ge=1, le=50)):
    if field not in grid.LAYER_FIELD.values():
        raise HTTPException(422, "Unknown field")
    return grid.best(field, check_category(category), limit)


@router.get("/grid-intelligence/report.pdf")
def grid_pdf(name: str = "residential", category: str = "pharmacy"):
    lay = grid_layer(name, category)
    field = grid.LAYER_FIELD[name] if name != "flood" else "residential_adjusted"
    return pdf(reports.grid_pdf(lay, grid.best(field, category, 15), category), "UrbanLens-grid.pdf")


@router.get("/grid-intelligence/cells.csv")
def grid_csv(category: str = "pharmacy"):
    rows = grid.scored(check_category(category))
    keys = ["id", "ward", "corporation", "lat", "lon", "residential", "residential_adjusted", "commercial", "opportunity",
            "competitors", "healthcare", "education", "transport", "environment", "infrastructure", "flood",
            "flood_level", "business_density", "population", "pop_density"]
    return csv_response(reports.rows_csv(keys, [[r[k] for k in keys] for r in rows], "grid"),
                        f"UrbanLens-grid-{category}.csv")


class SiteRequest(BaseModel):
    kind: Kind = "residential"
    category: str = "pharmacy"
    importance: dict[str, float] = Field(default_factory=dict)
    max_risk: Literal["Very Low", "Low", "Moderate", "High", "Very High"] | None = "High"
    min_coverage: float = Field(0.6, ge=0, le=1)


@router.post("/recommendations")
def recommendations(body: SiteRequest):
    if body.kind == "commercial":
        check_category(body.category)
    if any(not 0 <= v <= 5 for v in body.importance.values()):
        raise HTTPException(422, "Importance values must be between 0 and 5")
    try:
        res = intel.select_sites(body.kind, body.category, body.importance, body.max_risk, body.min_coverage)
    except ValueError as err:
        raise HTTPException(422, str(err)) from err
    with db.engine.begin() as c:
        c.execute(db.recommendation_results.insert().values(kind=body.kind, category=res["category"], weights=res["weights"],
                  results=[dict(rank=r["rank"], cell=r["cell"], score=r["score"]) for r in res["results"]], created=now()))
    return res


# ---------- scenarios ----------------------------------------------------------

class SimRequest(BaseModel):
    lat: float = Field(**LAT)
    lon: float = Field(**LON)
    name: str | None = Field(None, max_length=100)
    kind: Kind = "residential"
    category: str = "pharmacy"
    scenarios: list[dict] = Field(min_length=1, max_length=12)
    save: bool = False


def simulate(body: SimRequest, owner=None):
    cat = check_category(body.category) if body.kind == "commercial" else "other"
    with db.engine.connect() as c:
        live = snapshot_live(c, body.lat, body.lon)
    f, ev = point_features(body.lat, body.lon, live)
    comp = (scoring.category_config(cat).get("competitors") or [None])[0] if body.kind == "commercial" else None
    try:
        f2, notes, applied = scenarios.apply(f, body.scenarios, comp)
    except (ValueError, TypeError) as err:
        raise HTTPException(422, str(err)) from err
    score = (lambda x: scoring.residential(x)) if body.kind == "residential" else (lambda x: scoring.commercial(x, cat))
    o, s = score(f), score(f2)
    ro, rs = risk.assess(f, ev), risk.assess(f2, ev)
    ao, as_ = risk.adjust(o["score"], ro), risk.adjust(s["score"], rs)
    changes = []
    for po, ps in zip(o["parameters"], s["parameters"]):
        d = None if po["score"] is None or ps["score"] is None else round(ps["score"] - po["score"], 1)
        if d or (po["score"] is None) != (ps["score"] is None):
            changes.append(dict(key=po["key"], name=po["name"], original=po["score"], simulated=ps["score"], delta=d,
                                indicators=[dict(label=a["label"], original=a["value"], simulated=b["value"])
                                            for a, b in zip(po["indicators"], ps["indicators"]) if a["value"] != b["value"]]))
    delta = None if o["score"] is None or s["score"] is None else round(s["score"] - o["score"], 1)
    da = None if ao["score"] is None or as_["score"] is None else round(as_["score"] - ao["score"], 1)
    out = dict(hypothetical=True, label="HYPOTHETICAL SIMULATION — not a prediction",
               location=dict(lat=body.lat, lon=body.lon, name=body.name or f"{body.lat:.5f}, {body.lon:.5f}"),
               kind=body.kind, category=cat if body.kind == "commercial" else None,
               category_name=o.get("category_name"), applied=applied, notes=notes,
               original=dict(score=o["score"], risk_adjusted=ao["score"], risk=ro["overall"], coverage=o["coverage"]),
               simulated=dict(score=s["score"], risk_adjusted=as_["score"], risk=rs["overall"], coverage=s["coverage"]),
               delta=delta, delta_adjusted=da, changes=changes,
               original_parameters=o["parameters"], simulated_parameters=s["parameters"],
               method=scenarios.__doc__.strip())
    if body.save:
        with db.engine.begin() as c:
            out["saved_id"] = c.execute(db.simulation_scenarios.insert().values(
                owner=owner, name=out["location"]["name"], lat=body.lat, lon=body.lon, kind=body.kind,
                category=out["category"], scenarios=body.scenarios, original=o["score"], simulated=s["score"],
                created=now())).inserted_primary_key[0]
    return out


def owner_of(request: Request, response: Response | None = None, create=False):
    from app import account  # local import avoids a cycle
    with db.engine.connect() as c:
        email = account(c, request)
    if email:
        return email
    dev = request.cookies.get("urbanlens_device")
    if not dev and create and response is not None:
        dev = secrets.token_urlsafe(18)
        response.set_cookie("urbanlens_device", dev, max_age=86400 * 365, httponly=True, samesite="strict")
    return f"device:{dev}" if dev else None


@router.post("/scenarios/simulate")
def simulate_api(body: SimRequest, request: Request, response: Response):
    return simulate(body, owner_of(request, response, create=body.save))


@router.post("/scenarios/report.pdf")
def simulate_pdf(body: SimRequest):
    return pdf(reports.scenario_pdf(simulate(body.model_copy(update=dict(save=False)))), "UrbanLens-scenario.pdf")


@router.get("/scenarios/saved")
def saved_scenarios(request: Request):
    owner = owner_of(request)
    if not owner:
        return []
    with db.engine.connect() as c:
        return [dict(r) for r in c.execute(select(db.simulation_scenarios).where(db.simulation_scenarios.c.owner == owner)
                                           .order_by(db.simulation_scenarios.c.id.desc()).limit(50)).mappings()]


# ---------- comparison -----------------------------------------------------------

class Loc(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    lat: float = Field(**LAT)
    lon: float = Field(**LON)
    id: str | None = None


class CompareRequest(BaseModel):
    locations: list[Loc] = Field(min_length=2, max_length=5)
    category: str = "pharmacy"


def do_compare(body: CompareRequest):
    check_category(body.category)
    with db.engine.connect() as c:
        pts = [dict(l.model_dump(), live=snapshot_live(c, l.lat, l.lon)) for l in body.locations]
    return intel.compare(pts, body.category)


@router.post("/comparison")
def comparison(body: CompareRequest):
    return do_compare(body)


@router.post("/comparison/report.pdf")
def comparison_pdf(body: CompareRequest):
    return pdf(reports.comparison_pdf(do_compare(body)), "UrbanLens-comparison.pdf")


@router.post("/comparison/export.csv")
def comparison_csv(body: CompareRequest):
    cmp = do_compare(body)
    rows = []
    for l in cmp["locations"]:
        for kind in ("residential", "commercial"):
            a = l[kind]
            for p in a["result"]["parameters"]:
                rows.append([l["name"], kind, p["name"], p["weight"], p["score"], p["contribution"], p["coverage"]])
            rows.append([l["name"], kind, "OVERALL (risk-adjusted)", 100, a["risk_adjusted"]["score"], "", a["result"]["coverage"]])
    return csv_response(reports.rows_csv(["Location", "Kind", "Parameter", "Weight %", "Score /10", "Contribution", "Coverage"], rows, "cmp"),
                        "UrbanLens-comparison.csv")


# ---------- AI assistant -----------------------------------------------------

class Chat(BaseModel):
    question: str = Field(min_length=3, max_length=500)
    context: dict | None = None


@router.post("/ai-assistant/chat")
def chat(body: Chat):
    with db.engine.connect() as c:
        try:
            return assistant.answer(c, body.question, body.context)
        except Exception as err:  # never fail silently; surface a clear message
            log.exception("assistant failed")
            raise HTTPException(500, f"The assistant could not complete this analysis ({type(err).__name__}).") from err


@router.get("/ai-assistant/status")
def chat_status():
    import os
    p = os.getenv("URBANLENS_AI_PROVIDER", "")
    ready = bool(p and os.getenv("URBANLENS_AI_API_KEY") and os.getenv("URBANLENS_AI_MODEL"))
    return dict(llm=ready, provider=p if ready else None,
                note="Language model connected; answers are verified against analytical facts." if ready else
                "No language model configured. Answers are generated directly from the analytical engine.")


# ---------- data quality, trends ------------------------------------------------

@router.get("/data-quality/datasets")
def dataset_docs():
    return datasets.describe()


@router.get("/data-quality")
def data_quality(lat: float = Query(**LAT), lon: float = Query(**LON), kind: Kind = "residential",
                 category: str = "pharmacy"):
    a = run_assessment(lat, lon, kind, check_category(category), record=False)
    return dict(confidence=a["confidence"], coverage=a["result"]["coverage"], insufficient=a["result"]["insufficient"],
                suitability=a["score"])


@router.get("/trends")
def trends(area: str | None = None):
    with db.engine.connect() as c:
        aqi = [dict(r) for r in c.execute(select(db.environmental_observations).order_by(
            db.environmental_observations.c.station, db.environmental_observations.c.observed)).mappings()]
        snaps = [dict(r) for r in c.execute(select(db.snapshot_history).where(db.snapshot_history.c.area == area)
                                            .order_by(db.snapshot_history.c.updated)).mappings()] if area else []
    stations = {}
    for r in aqi:
        stations.setdefault(r["station"], []).append(dict(observed=r["observed"], value=r["value"]))
    def status(n):
        return "trend" if n >= 3 else "change between two observations" if n == 2 else "single observation (no trend)"
    return dict(
        air=[dict(station=k, observations=v, status=status(len(v))) for k, v in stations.items()],
        facilities=dict(area=area, snapshots=snaps, status=status(len(snaps)) if area else None,
                        note="Each 'Refresh from OpenStreetMap' stores a dated count snapshot. Trends need at least three."),
        population=dict(status="single observation (no trend)", note="Only Census 2011 is bundled. Add Census 2021/2027 ward tables to compare periods."),
        flood=dict(status="undated records", note="Published flood points carry no dates, so no time series can be built."),
        green_cover=dict(status="unavailable", note="No dated land-cover data is bundled (integration point: Sentinel-2 / ESA WorldCover)."),
        forecast=dict(available=False, note="No growth projection is shown: no forecasting model has been validated."))


# ---------- saved locations -----------------------------------------------------

class SavedIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    lat: float = Field(**LAT)
    lon: float = Field(**LON)
    kind: Kind = "residential"
    category: str | None = Field(None, max_length=40)
    notes: str = Field("", max_length=4000)


@router.get("/saved-locations")
def list_saved(request: Request):
    owner = owner_of(request)
    if not owner:
        return []
    with db.engine.connect() as c:
        return [dict(r) for r in c.execute(select(db.saved_locations).where(db.saved_locations.c.owner == owner)
                                           .order_by(db.saved_locations.c.id.desc())).mappings()]


@router.post("/saved-locations", status_code=201)
def add_saved(body: SavedIn, request: Request, response: Response):
    owner = owner_of(request, response, create=True)
    with db.engine.begin() as c:
        rid = c.execute(db.saved_locations.insert().values(owner=owner, created=now(), updated=now(),
                                                           **body.model_dump())).inserted_primary_key[0]
    return dict(id=rid, **body.model_dump())


class NoteIn(BaseModel):
    notes: str = Field("", max_length=4000)
    name: str | None = Field(None, min_length=1, max_length=100)


@router.put("/saved-locations/{rid}")
def update_saved(rid: int, body: NoteIn, request: Request):
    owner = owner_of(request)
    vals = dict(notes=body.notes, updated=now())
    if body.name:
        vals["name"] = body.name
    with db.engine.begin() as c:
        n = c.execute(db.saved_locations.update().where(db.saved_locations.c.id == rid, db.saved_locations.c.owner == owner)
                      .values(**vals)).rowcount
    if not n:
        raise HTTPException(404, "Saved location not found")
    return {"ok": True}


@router.delete("/saved-locations/{rid}")
def delete_saved(rid: int, request: Request):
    owner = owner_of(request)
    with db.engine.begin() as c:
        n = c.execute(db.saved_locations.delete().where(db.saved_locations.c.id == rid, db.saved_locations.c.owner == owner)).rowcount
    if not n:
        raise HTTPException(404, "Saved location not found")
    return {"ok": True}


# ---------- ML Intelligence -----------------------------------------------------

@router.get("/ml/summary", tags=["ML Intelligence"])
def ml_summary():
    return ml.get_ml_summary()


@router.get("/ml/cell/{cell_id}", tags=["ML Intelligence"])
def ml_cell(cell_id: str):
    res = ml.get_cell_ml_insights(cell_id)
    if res is None:
        raise HTTPException(404, "Grid cell not found")
    return res


@router.get("/ml/point", tags=["ML Intelligence"])
def ml_point(lat: float = Query(**LAT), lon: float = Query(**LON)):
    return ml.get_point_ml_insights(lat, lon)
