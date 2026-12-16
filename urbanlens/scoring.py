"""Transparent weighted scoring on a 0-10 scale.

    parameter score  = sum(indicator weight x normalised indicator) / sum(available indicator weights)
    overall score    = sum(parameter weight x parameter score) / sum(weights of scored parameters)

Normalised indicators are 0-10. Missing indicators are excluded and the remaining
weights renormalised; a parameter with less than ``min_parameter_coverage`` of its
indicator weight available is reported as "insufficient data" and excluded from
the overall score. Nothing missing is counted as zero.
"""
from __future__ import annotations

import math
from copy import deepcopy

from .config import CONFIG

DECIMALS = CONFIG["scale"]["decimals"]
MIN_COV = CONFIG["missing_data"]["min_parameter_coverage"]
PROVISIONAL = CONFIG["missing_data"]["provisional_below_coverage"]


def rnd(v):
    return None if v is None else round(float(v), DECIMALS)


def band(score, cfg=CONFIG):
    if score is None:
        return dict(label="Not rated", tone="none")
    for b in cfg["bands"]:
        if score >= b["min"]:
            return dict(label=b["label"], tone=b["tone"])
    return dict(label=cfg["bands"][-1]["label"], tone=cfg["bands"][-1]["tone"])


def normalize(value, norm: dict) -> float | None:
    """Map a raw indicator to 0-10. Returns None when value is None."""
    if value is None:
        return None
    t = norm["type"]
    v = float(value)
    if t == "decay":                      # distances: smaller is better
        full, zero = norm["full"], norm["zero"]
        s = 1.0 if v <= full else 0.0 if v >= zero else (zero - v) / (zero - full)
    elif t == "saturate":                 # counts: more is better up to a target
        s = min(1.0, max(0.0, v / norm["target"])) if norm["target"] > 0 else 0.0
    elif t == "exp_penalty":              # exposure / competitor count: more is worse
        s = math.exp(-max(0.0, v) / norm["scale"])
    elif t == "range":                    # linear between best and worst (either order)
        best, worst = norm["best"], norm["worst"]
        s = (v - worst) / (best - worst)
        s = min(1.0, max(0.0, s))
    elif t == "band":                     # piecewise-linear through [x, score] points
        pts = norm["points"]
        if v <= pts[0][0]:
            return float(pts[0][1])
        if v >= pts[-1][0]:
            return float(pts[-1][1])
        for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
            if x0 <= v <= x1:
                return float(y0 + (y1 - y0) * (v - x0) / (x1 - x0 or 1))
    elif t == "map":
        return float(norm["values"][str(int(v))])
    else:
        raise ValueError(f"Unknown normaliser {t}")
    return 10.0 * s


def _resolve(value, ctx):
    """Resolve "@a.b" references into a category config."""
    if isinstance(value, str) and value.startswith("@"):
        cur = ctx
        for part in value[1:].split("."):
            cur = cur[part]
        return cur
    if isinstance(value, dict):
        return {k: _resolve(v, ctx) for k, v in value.items()}
    return value


def score_parameter(spec: dict, features: dict, ctx: dict | None = None) -> dict:
    ctx = ctx or {}
    indicators, num, den, total = [], 0.0, 0.0, 0.0
    for ind in spec["indicators"]:
        w = float(_resolve(ind["weight"], ctx))
        if w <= 0:
            continue
        norm = _resolve(ind["norm"], ctx)
        raw = features.get(ind["feature"])
        s = normalize(raw, norm)
        total += w
        if s is not None:
            num += w * s
            den += w
        indicators.append(dict(feature=ind["feature"], label=ind["label"], unit=ind.get("unit", ""),
                               value=raw, score=rnd(s), weight=round(w, 3), available=s is not None))
    coverage = den / total if total else 0.0
    score = num / den if den and coverage >= MIN_COV else None
    for i in indicators:
        i["weight_share"] = round(i["weight"] / total, 3) if total else 0
    return dict(key=spec["key"], name=spec["name"], score=score, coverage=round(coverage, 3),
                status="scored" if score is not None else "insufficient",
                indicators=indicators, datasets=spec.get("datasets", []))


def aggregate(params: list[dict], weights: dict[str, float]) -> dict:
    scored = [p for p in params if p["score"] is not None and weights.get(p["key"], 0) > 0]
    wsum = sum(weights[p["key"]] for p in scored)
    nominal = sum(weights.get(p["key"], 0) for p in params)
    overall = sum(weights[p["key"]] * p["score"] for p in scored) / wsum if wsum else None
    coverage = sum(weights.get(p["key"], 0) * p["coverage"] * (p["score"] is not None) for p in params) / nominal if nominal else 0
    for p in params:
        w = weights.get(p["key"], 0)
        p["weight"] = w
        p["effective_weight"] = round(100 * w / wsum, 2) if p["score"] is not None and wsum else 0.0
        p["contribution"] = rnd(p["effective_weight"] / 100 * p["score"]) if p["score"] is not None else None
        p["points_lost"] = rnd(p["effective_weight"] / 100 * (10 - p["score"])) if p["score"] is not None else None
        p["score"] = rnd(p["score"])
        p["band"] = band(p["score"])
    return dict(score=rnd(overall), band=band(rnd(overall)), coverage=round(coverage, 3),
                provisional=coverage < PROVISIONAL, parameters=params,
                scored=[p["key"] for p in scored], insufficient=[p["key"] for p in params if p["score"] is None])


# ---------- residential ------------------------------------------------------------

def residential(features: dict, weights: dict | None = None, cfg=CONFIG) -> dict:
    specs = cfg["residential"]["parameters"]
    params = [score_parameter(s, features) for s in specs]
    w = dict(weights) if weights else {s["key"]: s["weight"] for s in specs}
    out = aggregate(params, w)
    out.update(kind="residential", label=cfg["residential"]["label"], weights=w)
    return out


# ---------- commercial -------------------------------------------------------------

def category_config(key: str, cfg=CONFIG) -> dict:
    cats = cfg["commercial"]["categories"]
    if key not in cats:
        raise KeyError(key)
    return dict(cats[key], key=key)


def commercial(features: dict, category: str = "other", weights: dict | None = None, cfg=CONFIG) -> dict:
    from .features import category_features
    cat = category_config(category, cfg)
    feats = dict(features)
    feats.update(category_features(features, cat))
    params = [score_parameter(s, feats, cat) for s in cfg["commercial"]["parameters"]]
    w = dict(weights) if weights else dict(cat["weights"])
    out = aggregate(params, w)
    out.update(kind="commercial", label=cfg["commercial"]["label"], category=category,
               category_name=cat["name"], weights=w, category_features={k: feats[k] for k in
               ("comp.count", "comp.pop_per_outlet", "comp.nearest", "anchor.n500")},
               competitors=cat.get("competitors", []), complementary=cat.get("complementary", []),
               competitor_radius=cat["competitor_radius"], notes=cat.get("notes"))
    out["opportunity"] = opportunity(feats, out, cat)
    out["competition_level"] = competition_level(feats, cat)
    return out


def competition_level(feats: dict, cat: dict) -> dict:
    n = feats.get("comp.count")
    if n is None:
        return dict(level="Unknown", count=None, note="Competitor data unavailable for this category here")
    tol = cat["competition"]["tolerance"]
    ratio = n / tol
    level = "Low" if ratio < 0.5 else "Moderate" if ratio < 1.2 else "High" if ratio < 2.5 else "Very High"
    return dict(level=level, count=int(n), radius=cat["competitor_radius"],
                note=f"{int(n)} mapped competitors within {cat['competitor_radius']} m; this category tolerates about {tol} before saturation")


def opportunity(feats: dict, result: dict, cat: dict) -> dict:
    """Analytical market-gap indicator (0-10): demand that is under-served by mapped competitors.

    opportunity = demand x (competition score / 10) x access gate x risk gate
    It is an indicator for further study, not evidence of unmet demand.
    """
    p = {x["key"]: x for x in result["parameters"]}
    demand, comp = p["demand"]["score"], p["competition"]["score"]
    access = [p[k]["score"] for k in ("access", "connectivity") if p[k]["score"] is not None]
    risk = p["risk"]["score"]
    if demand is None or comp is None:
        return dict(score=None, label="Insufficient data",
                    note="Needs both population/demand and competitor data for this category.")
    access_gate = min(1.0, (sum(access) / len(access)) / 5) if access else 0.8
    risk_gate = min(1.0, risk / 5) if risk is not None else 0.9
    score = demand * comp / 10 * access_gate * risk_gate
    label = "Strong" if score >= 6.5 else "Moderate" if score >= 4.5 else "Limited" if score >= 2.5 else "Weak"
    return dict(score=rnd(score), label=label + " analytical opportunity",
                components=dict(demand=demand, competition=comp, access_gate=round(access_gate, 2),
                                risk_gate=round(risk_gate, 2)),
                note="Indicator of potential under-representation relative to Census 2011 population. Not proven unmet demand.")


def apply_preferences(base: dict, importance: dict[str, float]) -> dict:
    """User importance (0-5) multiplies the configured weights, then renormalises to 100."""
    w = {k: base[k] * max(0.0, float(importance.get(k, 1))) for k in base}
    total = sum(w.values())
    if total <= 0:
        raise ValueError("At least one preference must be above zero")
    return {k: round(100 * v / total, 4) for k, v in w.items()}


def copy_features(f: dict) -> dict:
    return deepcopy(f)
