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

from . import db, grid, intel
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
    return "suitability"


def _brief(a):
    r = a["result"]
    return dict(name=a["location"]["name"], kind=a["kind"], category=r.get("category_name"),
                score=a["score"], risk_adjusted=a["risk_adjusted"]["score"], cap_reason=a["risk_adjusted"]["reason"],
                band=a["band"]["label"], confidence=a["confidence"]["score"], coverage=r["coverage"],
                parameters={p["name"]: p["score"] for p in r["parameters"]},
                insufficient=[p["name"] for p in r["parameters"] if p["score"] is None],
                risks={i["name"]: i["level"] for i in a["risk"]["items"] if i["available"]},
                positives=[p["name"] for p in a["explanation"]["positives"]],
                negatives=[p["name"] for p in a["explanation"]["negatives"]],
                improvements=[dict(change=i["change"], delta=i["delta"]) for i in a["explanation"]["improvements"] if i["change"]])


def build_facts(conn, question, context=None):
    context = context or {}
    kind_hint = context.get("kind")
    category = find_category(question) or context.get("category")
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
        facts["comparison"] = [_brief(assess_point(l["lat"], l["lon"], "commercial" if commercial else "residential",
                                                   category or "other", name=l["name"])) for l in locs]
    elif it == "opportunities":
        o = intel.opportunities(locs[0]["lat"], locs[0]["lon"])
        facts["opportunities"] = [dict(name=r["name"], score=r["risk_adjusted"], opportunity=r["opportunity"]["score"],
                                       competition=r["competition"]["level"]) for r in o["top"]]
        facts["not_ranked"] = [r["name"] for r in o["insufficient"]]
    else:
        l = locs[0]
        facts["assessment"] = _brief(assess_point(l["lat"], l["lon"], "commercial" if commercial else "residential",
                                                  category or "other", name=l["name"]))
    return facts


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
        lines = [f"- {a['name']}: {a['risk_adjusted']}/10 risk-adjusted ({a['score']}/10 before risk), data confidence {a['confidence']}/10"
                 for a in rows]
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
            body += " Risk screening: " + ", ".join(f"{k.lower()} {v.lower()}" for k, v in risks.items()) + "."
    elif it == "improve":
        body = "Simulated improvements (same model, hypothetical): " + "; ".join(
            f"{i['change']} → {'+' if (i['delta'] or 0) > 0 else ''}{i['delta']}" for i in a["improvements"]) + "." if a["improvements"] \
            else "No single-site change in the model would raise the score noticeably."
    else:
        body = ("Strengths: " + ", ".join(f"{k} {v}/10" for k, v in strong.items()) + ". " if strong else "") + \
               ("Weaknesses: " + ", ".join(f"{k} {v}/10" for k, v in weak.items()) + "." if weak else "")
        if risks:
            body += " Risk screening: " + ", ".join(f"{k.lower()} {v.lower()}" for k, v in risks.items()) + "."
    if a["insufficient"]:
        body += " Not scored for lack of data: " + ", ".join(a["insufficient"]) + "."
    return head + "\n" + body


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
          "Mention that risk is proximity screening, not a forecast, when you discuss risk. Be concise (under 150 words).")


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
