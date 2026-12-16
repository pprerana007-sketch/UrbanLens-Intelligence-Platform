"""Business Opportunity Finder, Smart Site Selector and multi-location comparison."""
from __future__ import annotations

import math

from . import grid, risk, scoring
from .config import CONFIG
from .features import point_features

LEVELS = CONFIG["risk"]["levels"]
MIN_RANK_COVERAGE = 0.7


def opportunities(lat, lon, live=None, top=5):
    """Score every business category at a point. Categories with < 70% data coverage are
    listed separately so missing competitor data cannot inflate a rank."""
    f, ev = point_features(lat, lon, live)
    rk = risk.assess(f, ev)
    rows = []
    for key in CONFIG["commercial"]["categories"]:
        r = scoring.commercial(f, key)
        adj = risk.adjust(r["score"], rk)
        rows.append(dict(category=key, name=r["category_name"], score=r["score"], risk_adjusted=adj["score"],
                         coverage=r["coverage"], opportunity=r["opportunity"], competition=r["competition_level"],
                         insufficient=r["insufficient"],
                         strengths=[p["name"] for p in r["parameters"] if p["score"] is not None and p["score"] >= 7][:3],
                         limits=[p["name"] for p in r["parameters"] if p["score"] is not None and p["score"] < 5][:3]))
    ranked = sorted([r for r in rows if r["coverage"] >= MIN_RANK_COVERAGE and r["risk_adjusted"] is not None],
                    key=lambda r: (-r["risk_adjusted"], -r["score"], -(r["opportunity"]["score"] or 0)))
    return dict(top=ranked[:top], ranked=ranked,
                insufficient=[r for r in rows if r not in ranked],
                risk=rk["overall"],
                note="Ranks only categories with at least 70% data coverage. Scores are suitability indicators, "
                     "not revenue or success predictions.")


def _dist(a, b):
    return math.hypot(a["lat"] - b["lat"], (a["lon"] - b["lon"]) * math.cos(math.radians(a["lat"]))) * 111195


def select_sites(kind="residential", category="other", importance=None, max_risk=None,
                 min_coverage=0.6, min_separation_m=2000, top=5):
    """Rank grid cells with user-adjusted weights; keep results spatially separated."""
    cfg_weights = ({p["key"]: p["weight"] for p in CONFIG["residential"]["parameters"]} if kind == "residential"
                   else dict(scoring.category_config(category)["weights"]))
    weights = scoring.apply_preferences(cfg_weights, importance or {})
    candidates = []
    for c in grid.cells():
        f = c["features"]
        res = scoring.residential(f, weights) if kind == "residential" else scoring.commercial(f, category, weights)
        if res["score"] is None or res["coverage"] < min_coverage:
            continue
        rk = risk.assess(f, dict(air=None))
        if max_risk and rk["cap_level"] and LEVELS.index(rk["cap_level"]) > LEVELS.index(max_risk):
            continue
        adj = risk.adjust(res["score"], rk)
        candidates.append((adj["score"], res["score"], c, res, rk, adj))
    candidates.sort(key=lambda t: (-t[0], -t[1]))
    picked = []
    for item in candidates:
        if all(_dist(item[2], p[2]) >= min_separation_m for p in picked):
            picked.append(item)
        if len(picked) == top:
            break
    out = []
    for rank, (adj_score, raw, c, res, rk, adj) in enumerate(picked, 1):
        ps = [p for p in res["parameters"] if p["score"] is not None]
        out.append(dict(rank=rank, cell=c["id"], lat=c["lat"], lon=c["lon"], bounds=c["bounds"], ward=c["ward"],
                        corporation=c["corporation"], score=adj_score, unadjusted=raw, band=scoring.band(adj_score),
                        coverage=res["coverage"], risk=rk["overall"], capped=adj["capped"],
                        advantages=[f"{p['name']} {p['score']}/10" for p in sorted(ps, key=lambda p: -p["score"])[:3]],
                        limitations=[f"{p['name']} {p['score']}/10" for p in sorted(ps, key=lambda p: p["score"])[:2]]
                                    + [f"{res_p} not scored (insufficient data)" for res_p in
                                       [p["name"] for p in res["parameters"] if p["score"] is None]],
                        explanation=f"Ranked {rank} of {len(candidates)} eligible 1 km cells with your weights; "
                                    f"strongest on {', '.join(p['name'].lower() for p in sorted(ps, key=lambda p: -p['contribution'])[:2])}."))
    return dict(kind=kind, category=category if kind == "commercial" else None, weights=weights,
                eligible=len(candidates), total_cells=len(grid.cells()), results=out,
                note=f"Cells need ≥{int(min_coverage * 100)}% data coverage; results are at least {min_separation_m / 1000:g} km apart. "
                     "Scores use the cell centroid.")


MODES = {
    "residential": ("Best residential location", lambda a: a["residential"]["risk_adjusted"]["score"]),
    "commercial": ("Best commercial location", lambda a: a["commercial"]["risk_adjusted"]["score"]),
    "business": ("Best location for the selected business", lambda a: a["commercial"]["result"]["opportunity"]["score"]),
    "connectivity": ("Best connectivity", lambda a: _param(a["commercial"], "connectivity")),
    "environment": ("Best environmental conditions", lambda a: _param(a["residential"], "environment")),
    "risk": ("Lowest identified risk", lambda a: -LEVELS.index(a["residential"]["risk"]["overall"])
             if a["residential"]["risk"]["overall"] else None),
}


def _param(a, key):
    return next((p["score"] for p in a["result"]["parameters"] if p["key"] == key), None)


def compare(points, category="other"):
    from .assessment import assess_point
    rows = []
    for p in points:
        r = assess_point(p["lat"], p["lon"], "residential", live=p.get("live"), name=p["name"])
        c = assess_point(p["lat"], p["lon"], "commercial", category, live=p.get("live"), name=p["name"])
        rows.append(dict(id=p.get("id"), name=p["name"], lat=p["lat"], lon=p["lon"], residential=r, commercial=c))
    winners = {}
    for mode, (label, fn) in MODES.items():
        vals = [(fn(a), a["name"]) for a in rows]
        vals = [v for v in vals if v[0] is not None]
        winners[mode] = dict(label=label, winner=max(vals)[1] if vals else None,
                             tie=len(vals) > 1 and sorted(vals)[-1][0] == sorted(vals)[-2][0])
    return dict(category=category, locations=rows, winners=winners)
