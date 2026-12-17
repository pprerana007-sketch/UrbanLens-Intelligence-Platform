"""Assemble a complete, explainable assessment for a point."""
from __future__ import annotations

from . import confidence, risk, scenarios, scoring
from .config import CONFIG
from .features import point_features

# Data-backed "what would improve it" probes: each is re-scored through the model.
PROBES = {
    "residential": {
        "healthcare": ("A hospital or clinic within 500 m", [dict(type="new_hospital", distance_m=500)]),
        "education": ("A school within 400 m", [dict(type="new_school", distance_m=400)]),
        "transport": ("A metro station within 600 m and 3 bus stops within 300 m",
                      [dict(type="transport", metro_distance_m=600, bus_stops=3, bus_distance_m=300)]),
        "environment": ("A park within 250 m", [dict(type="green_space", distance_m=250)]),
        "civic": ("A water main within 100 m", [dict(type="water", distance_m=100)]),
        "flood": ("Full drainage upgrade (up to 60% less flood exposure)", [dict(type="drainage", level=1)]),
    },
    "commercial": {
        "access": ("3 more bus stops within 300 m", [dict(type="transport", bus_stops=3, bus_distance_m=300)]),
        "connectivity": ("A metro station within 800 m", [dict(type="transport", metro_distance_m=800)]),
        "visibility": ("A site fronting an arterial road (30 m)", [dict(type="road", arterial_m=30)]),
        "risk": ("Full drainage upgrade", [dict(type="drainage", level=1)]),
        "parking": ("2 mapped parking facilities within 300 m", [dict(type="parking", distance_m=300, count=2)]),
    },
}


def score(kind, f, category="other", weights=None, include_sensitivity: bool = False):
    return (
        scoring.residential(f, weights, include_sensitivity=include_sensitivity)
        if kind == "residential"
        else scoring.commercial(f, category, weights, include_sensitivity=include_sensitivity)
    )


def competitor_category(category):
    cats = scoring.category_config(category).get("competitors", [])
    return cats[0] if cats else None


def explain(kind: str, result: dict, features: dict, category: str = "other", weights=None) -> dict:
    params = result["parameters"]
    scored = [p for p in params if p["score"] is not None]
    positives = sorted([p for p in scored if p["score"] >= 7], key=lambda p: -p["contribution"])
    negatives = sorted([p for p in scored if p["score"] < 5], key=lambda p: -p["points_lost"])
    def reason(p):
        avail = [i for i in p["indicators"] if i["available"]]
        best = max(avail, key=lambda i: i["score"], default=None)
        worst = min(avail, key=lambda i: i["score"], default=None)
        fmt = lambda i: f"{i['label'].lower()}: {_fmt(i['value'], i['unit'])} (scores {i['score']}/10)"  # noqa: E731
        return dict(key=p["key"], name=p["name"], score=p["score"], contribution=p["contribution"],
                    points_lost=p["points_lost"], strongest=best and fmt(best), weakest=worst and fmt(worst))
    improvements = []
    base = result["score"]
    for p in sorted(scored, key=lambda p: -p["points_lost"])[:4]:
        if p["points_lost"] < 0.15:
            continue
        if kind == "residential" and p["key"] == "amenities":
            label, sc = "A grocery store within 250 m", None
            f2 = dict(features)
            scenarios.add_facility(f2, "Groceries", 250)
        else:
            probe = PROBES[kind].get(p["key"])
            if not probe:
                improvements.append(dict(key=p["key"], name=p["name"], change=None, delta=None,
                                         note="Not changeable by a single site intervention in this model."))
                continue
            label, sc = probe
            f2, _, _ = scenarios.apply(features, sc, competitor_category(category))
        new = score(kind, f2, category, weights)["score"]
        delta = None if new is None or base is None else round(new - base, 1)
        improvements.append(dict(key=p["key"], name=p["name"], change=label, delta=delta,
                                 note=f"Simulated rating {new}/10 ({'+' if delta and delta > 0 else ''}{delta})"))
    return dict(
        summary=_summary(result, positives, negatives),
        positives=[reason(p) for p in positives], negatives=[reason(p) for p in negatives],
        insufficient=[dict(key=p["key"], name=p["name"], coverage=p["coverage"],
                           missing=[i["label"] for i in p["indicators"] if not i["available"]])
                      for p in params if p["score"] is None],
        partial=[dict(key=p["key"], name=p["name"], missing=[i["label"] for i in p["indicators"] if not i["available"]])
                 for p in scored if p["coverage"] < 1],
        improvements=improvements,
        contributions=[dict(key=p["key"], name=p["name"], contribution=p["contribution"],
                            points_lost=p["points_lost"], score=p["score"], weight=p["weight"],
                            effective_weight=p["effective_weight"]) for p in params],
        method="Contribution = effective weight x parameter score. Contributions add up to the overall score. "
               "Improvement estimates re-run the same model with the stated hypothetical change.")


def _fmt(v, unit):
    if v is None:
        return "unavailable"
    if unit == "m":
        return f"{v / 1000:.1f} km" if v >= 1000 else f"{round(v)} m"
    return f"{v:,.0f} {unit}".strip() if abs(v) >= 10 else f"{v:g} {unit}".strip()


def _summary(result, pos, neg):
    s = result["score"]
    if s is None:
        return "Not enough data to rate this location."
    text = f"{s}/10 ({result['band']['label'].lower()})."
    if pos:
        text += " Strongest: " + ", ".join(p["name"].lower() for p in pos[:3]) + "."
    if neg:
        text += " Weakest: " + ", ".join(p["name"].lower() for p in neg[:3]) + "."
    return text


def precautions(risk_result, features, kind):
    out = []
    lv = {i["key"]: i["level"] for i in risk_result["items"]}
    if lv.get("flood") in ("High", "Very High") or lv.get("waterlogging") in ("High", "Very High"):
        out.append("Visit after heavy rain; compare plot and road levels; ask neighbours for dated waterlogging evidence.")
    if lv.get("drainage") in ("High", "Moderate"):
        out.append("Check the survey-level drain buffer with GBA/BDA before buying or building.")
    if lv.get("air") in ("High", "Very High"):
        out.append("Check recent CPCB/KSPCB readings; the bundled AQI is a single snapshot.")
    if lv.get("emergency") in ("High", "Very High"):
        out.append("Test emergency travel times to the nearest hospital and fire station.")
    if features.get("water.line_m") is not None and features["water.line_m"] > 800:
        out.append("Confirm BWSSB connection status; budget for tanker supply if unconnected.")
    if kind == "commercial":
        out.append("Validate footfall at the actual frontage at different times; residential demand uses Copernicus GHS-POP 2025 and 2011 worker ratios.")
    out.append("Verify title, approvals and zoning for the exact parcel with the issuing authorities.")
    return out


def water_infrastructure_status(features: dict) -> dict:
    """Explicitly distinguish mapped BWSSB pipeline proximity from unverified household water supply."""
    line_m = features.get("water.line_m")
    unverified = "Unverified — requires BWSSB / site confirmation"
    return {
        "mapped_pipeline_proximity_m": line_m,
        "mapped_pipeline_status": (
            f"{round(line_m)} m to nearest mapped BWSSB supply line (simplified subset)"
            if line_m is not None
            else "Outside mapped BWSSB core service area"
        ),
        "mapped_pipeline_basis": "proximity_screening",
        "household_connection_status": unverified,
        "supply_schedule_status": unverified,
        "groundwater_status": unverified,
        "official_portal": "https://bwssb.karnataka.gov.in/",
        "note": (
            "Mapped BWSSB pipeline proximity measures straight-line distance to a simplified public "
            "line dataset only. Actual household water connection, Cauvery supply schedule, pressure, "
            "and borewell/groundwater status remain unverified until confirmed with BWSSB and on site."
        ),
    }


def assess_point(lat, lon, kind="residential", category="other", weights=None, live=None, name=None) -> dict:
    f, ev = point_features(lat, lon, live)
    res = score(kind, f, category, weights, include_sensitivity=True)
    sens = res.pop("sensitivity_analysis")
    rk = risk.assess(f, ev)
    adj = risk.adjust(res["score"], rk)
    conf = confidence.assess(res, f, live=bool(live))
    exp = explain(kind, res, f, category, weights)
    water = water_infrastructure_status(f)
    nearby = sorted(ev["nearest"].items(), key=lambda kv: kv[1]["metres"])
    out = dict(location=dict(lat=lat, lon=lon, name=name or f"{lat:.5f}, {lon:.5f}", ward=ev["ward"],
                             census_ward=ev["census_ward"]),
               kind=kind, result=res, score=res["score"], band=res["band"], risk=rk, risk_adjusted=adj,
               confidence=conf, explanation=exp, sensitivity_analysis=sens,
               water_infrastructure=water, precautions=precautions(rk, f, kind),
               nearby=[dict(category=c, **v) for c, v in nearby],
               evidence=dict(flood=ev["flood"][:25], air=ev["air"], population=ev["population"],
                             population_provenance=ev.get("population_provenance")),
               population_provenance=ev.get("population_provenance"),
               features=f, live=dict(used=bool(live), updated=live.get("updated") if live else None),
               config_version=CONFIG["version"], assessed_at=sens["assessed_at"], scale="0-10")
    if kind == "commercial":
        out["competitors_nearby"] = competitors(lat, lon, res)
    return out


def competitors(lat, lon, res, limit=40):
    from .features import facility_indexes
    from .geo import to_utm
    x, y = to_utm(lat, lon)
    _, idx = facility_indexes()
    out = {}
    for group, cats, radius in (("competitors", res["competitors"], max(res["competitor_radius"], 1000)),
                                ("complementary", res["complementary"], 500)):
        rows = []
        for c in cats:
            if c in idx:
                rows += [dict(name=r["name"], category=c, lat=r["lat"], lon=r["lon"], metres=round(d),
                              address=r.get("address", "")) for r, d in idx[c].within(x, y, radius)]
        out[group] = sorted(rows, key=lambda r: r["metres"])[:limit]
    return out
