"""UrbanLens AI: answers grounded in the analytical APIs.

1. The question is parsed (rule-based) into an intent, locations and a business category.
2. The matching engines run and return a ``facts`` dictionary.
3. Without a configured language model, a deterministic template answer is built from the facts.
   With one (URBANLENS_AI_PROVIDER=anthropic|openai, URBANLENS_AI_API_KEY, URBANLENS_AI_MODEL),
   the model may only rephrase the facts. Every number in its reply must appear in the facts;
   otherwise the template answer is returned instead.
"""
from __future__ import annotations

import json
import os
import re

import httpx
from sqlalchemy import select

from . import db, grid, intel, ml, routing
from .assessment import assess_point
from .config import CONFIG

CATEGORY_WORDS = {
    "pharmacy": ["pharmacy", "chemist", "medical store", "drugstore"],
    "restaurant": ["restaurant", "cafe", "café", "eatery", "food outlet", "hotel"],
    "supermarket": ["supermarket", "hypermarket"],
    "grocery": ["grocery", "kirana", "provision store"],
    "retail": ["clothing", "retail", "boutique", "apparel"],
    "education": ["school", "college", "coaching", "tuition", "educational"],
    "healthcare": ["clinic", "hospital", "diagnostic", "healthcare"],
    "office": ["office", "coworking", "co-working"],
    "fitness": ["gym", "fitness", "yoga"],
    "electronics": ["electronics", "mobile shop", "gadget"],
    "salon": ["salon", "beauty", "parlour", "parlor", "spa"],
}


def find_locations(conn, text):
    t = " " + re.sub(r"[^a-z0-9 ]", " ", text.lower()) + " "
    rows = conn.execute(select(db.areas.c.id, db.areas.c.name, db.areas.c.lat, db.areas.c.lon)).all()
    hits = []
    for r in sorted(rows, key=lambda r: -len(r.name)):
        n = " " + re.sub(r"[^a-z0-9 ]", " ", r.name.lower()).strip() + " "
        if len(n) > 4 and n in t and not any(n.strip() in h["name"].lower() for h in hits):
            hits.append(dict(id=r.id, name=r.name, lat=r.lat, lon=r.lon, pos=t.index(n)))
            t = t.replace(n, " ")
    return [dict(h) for h in sorted(hits, key=lambda h: h["pos"])][:4]


def find_category(text):
    t = text.lower()
    for k, words in CATEGORY_WORDS.items():
        if any(w in t for w in words):
            return k
    return None


def intent(text):
    t = text.lower()
    if re.search(r"\bcompare\b|\bversus\b|\bvs\.?\b|better for|which (locality|area|one) is better", t):
        return "compare"
    if re.search(r"where (should|can|could) i (open|start|set up)|best (place|area|location)s? (to|for) (open|start)", t):
        return "site"
    if re.search(r"grid|cells?\b", t):
        return "grid"
    if re.search(r"(lower|low|least|less) flood|flood.?safe|safest", t):
        return "low_flood"
    if re.search(r"improv|increase|raise|boost", t):
        return "improve"
    if re.search(r"why .*(low|high|score|rating)|explain .*score", t):
        return "why"
    if re.search(r"disadvantage|downside|cons\b|problem|risk", t):
        return "disadvantages"
    if re.search(r"business|opportunit|what (shop|store) ", t):
        return "opportunities"
    if re.search(r"\bpopulation\b|\bdensity\b|\bgrowth\b|\bcensus\b|\bghs\b|\bdemograph", t):
        return "population"
    if re.search(r"\baccess\b|\broute\b|\brouting\b|\bcommute\b|\bwalk|\bdriv|\bmetro\b", t):
        return "access"
    return "suitability"


def _detect_access_mode(question: str, context: dict | None = None) -> str:
    t = question.lower()
    if re.search(r"\bdriv|\bcar\b|\bauto\b", t):
        return "drive"
    if re.search(r"\bcycl|\bbik", t):
        return "bicycle"
    if context and context.get("mode") in ("walk", "drive", "bicycle"):
        return context["mode"]
    return "walk"


def _ml_context_for_point(lat: float, lon: float, kind: str, category: str | None) -> dict:
    pt = ml.get_point_ml_insights(lat, lon)
    fs = ml.get_flood_susceptibility(lat, lon)
    top_fs = fs["top_drivers"][0] if fs.get("top_drivers") else None
    out = {
        "cell_id": pt["cell_id"],
        "distance_to_centroid_m": pt["distance_m"],
        "archetype_model": "PCA+KMeans",
        "archetype": pt["cluster_label"],
        "outlier_model": "IsolationForest",
        "is_outlier": pt["is_outlier"],
        "anomaly_score": pt["anomaly_score"],
        "outlier_reason": pt.get("reason"),
        "flood_susceptibility_model": "XGBoost (Spatial Block CV + SHAP)",
        "flood_susceptibility_pct": fs["probability_pct"],
        "flood_susceptibility_band": fs["band"],
        "flood_top_shap_driver": (
            {
                "label": top_fs["label"],
                "value": top_fs["value"],
                "shap_impact": top_fs["shap_impact"],
                "direction": top_fs["direction"],
            }
            if top_fs
            else None
        ),
        "flood_distinction_note": (
            "Static spatial flood susceptibility model (not a real-time forecast); "
            "strictly separate from historical BBMP/KSRSAC flood evidence."
        ),
    }
    if kind == "commercial" and category:
        gap = ml.get_commercial_gap(lat, lon, category)
        out["commercial_market_gap"] = {
            "model": "LightGBM (Spatial Block CV + SHAP)" if gap.get("supported") else None,
            "supported": gap["supported"],
            "status": gap["status"],
            "category": gap.get("category"),
            "mapped_category": gap.get("mapped_category"),
            "proxy_type": gap.get("proxy_type"),
            "expected_outlets_1km": gap.get("expected_outlets"),
            "actual_outlets_1km": gap.get("actual_outlets"),
            "residual_gap": gap.get("residual_gap"),
            "residual_z": gap.get("residual_z"),
            "top_shap_driver": gap["top_drivers"][0]["label"] if gap.get("top_drivers") else None,
        }
    return out


def _access_context_for_point(lat: float, lon: float, mode: str = "walk") -> dict:
    acc = routing.nearest_access(
        lat,
        lon,
        mode=mode,
        categories=["metro", "hospital", "bus_stop"],
        allow_network=False,
    )
    return {
        "mode": acc["mode"],
        "routing_source": acc["routing_source"],
        "is_fallback": acc["is_fallback"],
        "status_label": acc["label"],
        "note": acc["note"],
        "facilities": [
            {
                "key": item["key"],
                "label": item["label"],
                "name": item["name"],
                "straight_line_distance_m": item["straight_line_distance_m"],
                "road_distance_m": item["road_distance_m"],
                "travel_time_min": item["travel_time_min"],
                "routing_source": item["routing_source"],
            }
            for item in acc["facilities"]
            if item["found"]
        ],
    }


def _population_context_for_assessment(a: dict) -> dict:
    prov = a.get("population_provenance") or {}
    ev_1k = (a.get("evidence", {}).get("population") or {}).get(1000, {})
    matched = ev_1k.get("matched_footprint") or {}
    f = a["features"]
    return {
        "available": prov.get("available", False),
        "year": prov.get("year"),
        "dataset_key": prov.get("dataset_key"),
        "provenance_label": prov.get("provenance_label"),
        "data_type": prov.get("data_type"),
        "observed_vs_estimated": prov.get("observed_vs_estimated"),
        "residents_1km": f.get("pop.r1000"),
        "ward_density_km2": f.get("pop.density"),
        "baseline_2011_label": prov.get("baseline_label"),
        "census_2011_1km": matched.get("pop_2011") if matched else ev_1k.get("population_2011"),
        "growth_2011_2025_pct": f.get("pop.growth_2011_2025"),
        "growth_cagr_pct": f.get("pop.growth_cagr_2011_2025"),
        "literacy_2011_pct": f.get("pop.literacy"),
    }


def _brief(a, category=None, access_mode="walk"):
    r = a["result"]
    lat, lon = a["location"]["lat"], a["location"]["lon"]
    sens = a.get("sensitivity_analysis") or {}
    return dict(name=a["location"]["name"], kind=a["kind"], category=r.get("category_name"),
                score=a["score"], risk_adjusted=a["risk_adjusted"]["score"], cap_reason=a["risk_adjusted"]["reason"],
                band=a["band"]["label"], confidence=a["confidence"]["score"], coverage=r["coverage"],
                sensitivity=dict(min_score=sens.get("min_score"), max_score=sens.get("max_score"),
                                 max_delta=sens.get("max_delta")),
                parameters={p["name"]: p["score"] for p in r["parameters"]},
                insufficient=[p["name"] for p in r["parameters"] if p["score"] is None],
                risks={i["name"]: i["level"] for i in a["risk"]["items"] if i["available"]},
                positives=[p["name"] for p in a["explanation"]["positives"]],
                negatives=[p["name"] for p in a["explanation"]["negatives"]],
                improvements=[dict(change=i["change"], delta=i["delta"]) for i in a["explanation"]["improvements"] if i["change"]],
                population=_population_context_for_assessment(a),
                ml_insights=_ml_context_for_point(lat, lon, a["kind"], category),
                access=_access_context_for_point(lat, lon, mode=access_mode),
                water_infrastructure=a.get("water_infrastructure"))


def build_facts(conn, question, context=None):
    context = context or {}
    kind_hint = context.get("kind")
    category = find_category(question) or context.get("category")
    access_mode = _detect_access_mode(question, context)
    locs = find_locations(conn, question)
    if not locs and context.get("lat") is not None:
        locs = [dict(name=context.get("name") or "Selected location", lat=float(context["lat"]), lon=float(context["lon"]))]
    it = intent(question)
    commercial = bool(category) or kind_hint == "commercial"
    facts = dict(intent=it, category=category, locations=[l["name"] for l in locs], scale="0-10")
    if it == "site":
        res = intel.select_sites("commercial" if commercial else "residential", category or "other", max_risk="Moderate")
        facts["site_selector"] = [dict(rank=r["rank"], ward=r["ward"], score=r["score"], risk=r["risk"],
                                       advantages=r["advantages"]) for r in res["results"]]
        facts["eligible_cells"] = res["eligible"]
    elif it in ("grid", "low_flood"):
        if it == "low_flood":
            rows = sorted([r for r in grid.scored() if r["flood"] is not None and r["residential_adjusted"] is not None],
                          key=lambda r: (r["flood"], -r["residential_adjusted"]))[:5]
            facts["lowest_flood_cells"] = [dict(ward=r["ward"], flood_exposure=r["flood"], level=r["flood_level"],
                                                residential=r["residential_adjusted"]) for r in rows]
        else:
            field = "commercial" if commercial else "residential_adjusted"
            facts["best_cells"] = [dict(ward=r["ward"], score=r[field], cell=r["id"])
                                   for r in grid.best(field, category or "other", 5)]
    elif not locs:
        facts["error"] = "No location found. Name a Bengaluru locality or select one on the map."
    elif it == "compare" and len(locs) >= 2:
        cat_use = category or "other"
        facts["comparison"] = [_brief(assess_point(l["lat"], l["lon"], "commercial" if commercial else "residential",
                                                   cat_use, name=l["name"]),
                                      category=cat_use if commercial else None, access_mode=access_mode)
                               for l in locs]
    elif it == "opportunities":
        o = intel.opportunities(locs[0]["lat"], locs[0]["lon"])
        facts["opportunities"] = [dict(name=r["name"], score=r["risk_adjusted"], opportunity=r["opportunity"]["score"],
                                       competition=r["competition"]["level"]) for r in o["top"]]
        facts["not_ranked"] = [r["name"] for r in o["insufficient"]]
        facts["ml_insights"] = _ml_context_for_point(locs[0]["lat"], locs[0]["lon"], "commercial", category or "restaurant")
    else:
        l = locs[0]
        cat_use = category or "other"
        facts["assessment"] = _brief(
            assess_point(l["lat"], l["lon"], "commercial" if commercial else "residential", cat_use, name=l["name"]),
            category=cat_use if commercial else None,
            access_mode=access_mode,
        )
    return facts


def _pop_summary_text(pop: dict) -> str:
    if not pop or not pop.get("available"):
        return "Population data is unavailable outside dataset coverage."
    parts = []
    if pop.get("residents_1km") is not None:
        parts.append(
            f"Population: {pop['residents_1km']:,} residents within 1 km "
            f"({pop.get('provenance_label')} — estimated gridded data, distinct from {pop.get('baseline_2011_label')})"
        )
    if pop.get("growth_2011_2025_pct") is not None:
        g = pop["growth_2011_2025_pct"]
        parts.append(f"matched-footprint 2011–2025 change {'+' if g > 0 else ''}{g}%")
    if pop.get("literacy_2011_pct") is not None:
        parts.append(f"Census 2011 literacy {pop['literacy_2011_pct']}%")
    return "; ".join(parts) + "." if parts else ""


def _ml_summary_text(ml_info: dict) -> str:
    if not ml_info:
        return ""
    out_txt = (
        f"outlier ({ml_info['outlier_reason']})"
        if ml_info.get("is_outlier") and ml_info.get("outlier_reason")
        else ("flagged outlier" if ml_info.get("is_outlier") else "typical profile")
    )
    drv = ml_info.get("flood_top_shap_driver")
    drv_txt = f", top SHAP driver: {drv['label']}" if drv else ""
    parts = [
        f"ML cell {ml_info['cell_id']}: PCA+KMeans archetype '{ml_info['archetype']}', IsolationForest {out_txt}",
        f"XGBoost Flood Susceptibility {ml_info['flood_susceptibility_pct']}% ({ml_info['flood_susceptibility_band']}{drv_txt}; static model, distinct from historical BBMP flood records and not a forecast)",
    ]
    gap = ml_info.get("commercial_market_gap")
    if gap:
        if gap.get("supported"):
            parts.append(
                f"LightGBM Market-Gap ({gap['mapped_category']}): {gap['status']} "
                f"(expected {gap['expected_outlets_1km']} vs mapped {gap['actual_outlets_1km']} within 1 km)"
            )
        else:
            parts.append(f"LightGBM Market-Gap: unsupported for {gap.get('category')}")
    return ". ".join(parts) + "."


def _access_summary_text(acc: dict) -> str:
    if not acc:
        return ""
    facs = acc.get("facilities") or []
    mode = acc.get("mode", "walk")
    if not acc.get("is_fallback"):
        net_label = "OSM road network" if acc.get("routing_source") == routing.ROUTING_SOURCE_OSRM else "OSM/Valhalla road network"
        top = ", ".join(
            f"{f['label']} ({f['name']}: {f['road_distance_m']} m, {f['travel_time_min']} min)"
            for f in facs[:2]
        )
        return f"Access ({mode}, {net_label}): {top}." if top else f"Access ({mode}, {net_label})."
    top = ", ".join(
        f"{f['label']} ({f['name']}: {f['straight_line_distance_m']} m straight-line)"
        for f in facs[:2]
    )
    return (
        f"Access ({mode}, straight-line fallback — Valhalla offline, no road travel time): {top}."
        if top
        else f"Access ({mode}, straight-line fallback — Valhalla offline, no road travel time)."
    )


def template_answer(facts):
    if "error" in facts:
        return facts["error"]
    if "site_selector" in facts:
        rows = facts["site_selector"]
        if not rows:
            return "No grid cell meets the requirements with the available data."
        return ("Top 1 km grid cells from the Smart Site Selector (risk-adjusted, out of 10):\n" +
                "\n".join(f"{r['rank']}. {r['ward']}: {r['score']}/10, overall risk {r['risk']}; strengths {', '.join(r['advantages'])}" for r in rows))
    if "lowest_flood_cells" in facts:
        return ("Grid cells with the lowest published flood-record exposure (proximity screening, not a forecast):\n" +
                "\n".join(f"- {r['ward']}: exposure index {r['flood_exposure']}, {r['level']} level, residential {r['residential']}/10"
                          for r in facts["lowest_flood_cells"]))
    if "best_cells" in facts:
        return "Best-scoring grid cells:\n" + "\n".join(f"- {r['ward']} (cell {r['cell']}): {r['score']}/10" for r in facts["best_cells"])
    if "comparison" in facts:
        rows = sorted(facts["comparison"], key=lambda a: -(a["risk_adjusted"] or -1))
        lines = []
        for a in rows:
            pop = a.get("population") or {}
            ml_info = a.get("ml_insights") or {}
            extra = []
            if pop.get("residents_1km") is not None:
                extra.append(f"GHS-POP 2025 est. {pop['residents_1km']:,} within 1 km")
            if ml_info.get("archetype"):
                extra.append(f"archetype {ml_info['archetype']}")
            if ml_info.get("flood_susceptibility_pct") is not None:
                extra.append(f"ML flood susceptibility {ml_info['flood_susceptibility_pct']}%")
            lines.append(
                f"- {a['name']}: {a['risk_adjusted']}/10 risk-adjusted ({a['score']}/10 before risk), data confidence {a['confidence']}/10"
                + (f" · {'; '.join(extra)}" if extra else "")
            )
        return f"{rows[0]['name']} rates highest" + (f" for a {rows[0]['category'].lower()}" if rows[0]["category"] else "") + ".\n" + "\n".join(lines)
    if "opportunities" in facts:
        txt = "Best-suited business categories here (out of 10):\n" + "\n".join(
            f"- {r['name']}: {r['score']}/10, competition {r['competition'].lower()}" for r in facts["opportunities"])
        if facts["not_ranked"]:
            txt += "\nNot ranked for lack of competitor data: " + ", ".join(facts["not_ranked"]) + "."
        return txt
    a = facts["assessment"]
    it = facts["intent"]
    head = f"{a['name']} rates {a['risk_adjusted']}/10" + (f" for a {a['category'].lower()}" if a["category"] else " for residential use") + \
           f" ({a['band'].lower()}; data confidence {a['confidence']}/10)."
    if a["cap_reason"]:
        head += f" Before the risk cap it was {a['score']}/10: {a['cap_reason']}."
    weak = {k: v for k, v in a["parameters"].items() if v is not None and v < 5}
    strong = {k: v for k, v in a["parameters"].items() if v is not None and v >= 7}
    risks = {k: v for k, v in a["risks"].items() if v in ("High", "Very High", "Moderate")}
    if it in ("disadvantages", "why"):
        body = ("Weakest factors: " + ", ".join(f"{k} {v}/10" for k, v in weak.items()) + "." if weak
                else "No factor scores below 5/10.")
        if risks:
            body += " Historical/proximity risk screening: " + ", ".join(f"{k.lower()} {v.lower()}" for k, v in risks.items()) + "."
    elif it == "improve":
        body = "Simulated improvements (same model, hypothetical): " + "; ".join(
            f"{i['change']} → {'+' if (i['delta'] or 0) > 0 else ''}{i['delta']}" for i in a["improvements"]) + "." if a["improvements"] \
            else "No single-site change in the model would raise the score noticeably."
    elif it == "population":
        body = _pop_summary_text(a.get("population") or {})
    elif it == "access":
        body = _access_summary_text(a.get("access") or {})
    else:
        body = ("Strengths: " + ", ".join(f"{k} {v}/10" for k, v in strong.items()) + ". " if strong else "") + \
               ("Weaknesses: " + ", ".join(f"{k} {v}/10" for k, v in weak.items()) + "." if weak else "")
        if risks:
            body += " Historical/proximity risk screening: " + ", ".join(f"{k.lower()} {v.lower()}" for k, v in risks.items()) + "."
    if a["insufficient"]:
        body += " Not scored for lack of data: " + ", ".join(a["insufficient"]) + "."
    extra_lines = [line for line in (
        _pop_summary_text(a.get("population") or {}) if it != "population" else "",
        _ml_summary_text(a.get("ml_insights") or {}),
        _access_summary_text(a.get("access") or {}) if it != "access" else "",
    ) if line]
    return "\n".join([head, body, *extra_lines])


def _numbers(text):
    return {n.rstrip(".").replace(",", "") for n in re.findall(r"\d[\d,]*\.?\d*", text)}


def grounded(reply, facts):
    allowed = _numbers(json.dumps(facts))
    allowed |= {str(i) for i in range(0, 11)}
    bad = [n for n in _numbers(reply) if n not in allowed and n.rstrip("0").rstrip(".") not in allowed]
    return not bad, bad


SYSTEM = ("You are UrbanLens AI for Bengaluru location decisions. Answer ONLY from the JSON facts provided. "
          "All ratings are out of 10. Do not introduce any number, place, facility count, population, prediction "
          "or business outcome that is not in the facts. If the facts lack something, say it is unavailable. "
          "Distinguish estimated GHS-POP 2025 gridded population from the official 2011 census baseline, "
          "distinguish XGBoost spatial flood susceptibility from historical BBMP flood records (noting no real-time "
          "forecast exists), and note whether access distances come from Valhalla road networks or straight-line "
          "fallback. Mention that risk is proximity screening, not a forecast, when you discuss risk. Be concise (under 180 words).")


def llm(question, facts):
    provider = os.getenv("URBANLENS_AI_PROVIDER", "").lower()
    key = os.getenv("URBANLENS_AI_API_KEY", "")
    model = os.getenv("URBANLENS_AI_MODEL", "")
    if not provider or not key or not model:
        return None
    prompt = f"Question: {question}\n\nFacts (JSON):\n{json.dumps(facts)}"
    if provider == "anthropic":
        r = httpx.post(os.getenv("URBANLENS_AI_URL", "https://api.anthropic.com/v1/messages"),
                       headers={"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
                       json=dict(model=model, max_tokens=500, system=SYSTEM, messages=[dict(role="user", content=prompt)]),
                       timeout=40)
        r.raise_for_status()
        return "".join(b.get("text", "") for b in r.json()["content"])
    r = httpx.post(os.getenv("URBANLENS_AI_URL", "https://api.openai.com/v1/chat/completions"),
                   headers={"Authorization": f"Bearer {key}"},
                   json=dict(model=model, messages=[dict(role="system", content=SYSTEM), dict(role="user", content=prompt)]),
                   timeout=40)
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"]


def answer(conn, question, context=None):
    facts = build_facts(conn, question, context)
    fallback = template_answer(facts)
    mode, note = "template", "Answer built directly from UrbanLens analytical results (no language model configured)."
    try:
        reply = llm(question, facts)
    except (httpx.HTTPError, KeyError, ValueError) as err:
        reply, note = None, f"Language model unavailable ({type(err).__name__}); showing the analytical answer."
    if reply:
        ok, bad = grounded(reply, facts)
        if ok:
            mode, note, fallback = "llm", "Phrased by the configured language model from UrbanLens facts; numbers verified.", reply
        else:
            note = f"Language-model reply contained unverified numbers ({', '.join(bad[:5])}); showing the analytical answer instead."
    return dict(answer=fallback, mode=mode, note=note, facts=facts)
