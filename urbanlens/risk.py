"""Urban risk screening with explicit evidence types and a risk-adjusted rating.

Every indicator states its basis: proximity-based screening, historical
observation, model prediction or validated forecast. This installation has no
validated predictive model, so nothing is labelled as a prediction.
"""
from __future__ import annotations

from .config import CONFIG
from .datasets import EVIDENCE_TYPES
from .scoring import rnd

R = CONFIG["risk"]
LEVELS = R["levels"]


def level_for(value, thresholds):
    if value is None:
        return None
    for i, t in enumerate(thresholds):
        if value < t:
            return LEVELS[i]
    return LEVELS[-1]


def _item(key, name, value, level, basis, evidence, unit="", datasets=()):
    return dict(key=key, name=name, value=value, unit=unit, level=level, available=level is not None,
                basis=basis, basis_label=EVIDENCE_TYPES[basis], evidence=evidence, datasets=list(datasets))


def assess(features: dict, evidence: dict) -> dict:
    f = features
    items = []
    th = R["flood_thresholds"]
    fp = f.get("flood.flood_prone_exposure")
    items.append(_item("flood", "Flood susceptibility", fp, level_for(fp, th), "proximity_screening",
                       "Distance-weighted count of published flood-prone localities within 1.5 km" if fp is not None
                       else "Outside the published flood dataset coverage", "index", ["flood"]))
    wl = f.get("flood.waterlogging_exposure")
    items.append(_item("waterlogging", "Waterlogging susceptibility", wl, level_for(wl, th), "proximity_screening",
                       "Distance-weighted published low-lying areas and vulnerable points within 1.5 km" if wl is not None
                       else "Outside the published flood dataset coverage", "index", ["flood"]))
    bc = f.get("drain.buffer_class")
    if bc is None:
        dl, dtxt = None, "Outside mapped drain coverage"
    else:
        dl = {0: "Low", 1: "Moderate", 2: "High"}[int(bc)]
        p, s = f.get("drain.primary_m"), f.get("drain.secondary_m")
        dtxt = ("Within the 50 m primary-drain buffer" if bc == 2 else
                "Within the 35 m secondary-drain buffer" if bc == 1 else
                "Outside mapped drain buffers" + (f"; nearest primary drain {round(p)} m" if p is not None else ""))
        if bc == 0 and (s is not None and s < 100 or p is not None and p < 120):
            dl = "Low"
        elif bc == 0:
            dl = "Very Low"
    items.append(_item("drainage", "Drainage-related vulnerability", bc, dl, "proximity_screening", dtxt, "class", ["drains"]))
    aqi = f.get("air.aqi")
    station = evidence.get("air")
    items.append(_item("air", "Air-quality exposure", aqi, level_for(aqi, R["aqi_thresholds"]), "historical_observation",
                       f"AQI {int(aqi)} at {station['name']} ({station['metres']} m away), {station['observed']}. Single reading, not an annual mean."
                       if aqi is not None and station else "No monitoring station within 8 km", "AQI", ["aqi"]))
    items.append(_item("heat", "Urban heat exposure", None, None, "unavailable",
                       "No land-surface temperature dataset is bundled. See dataset documentation for the integration point.",
                       "", ["heat"]))
    worst, parts = None, []
    for cat, thr in R["emergency_thresholds"].items():
        d = f.get(f"nearest.{cat}")
        lv = level_for(d, thr)
        parts.append(f"{cat.lower()} {round(d)} m" if d is not None else f"{cat.lower()} unknown")
        if lv and (worst is None or LEVELS.index(lv) > LEVELS.index(worst)):
            worst = lv
    items.append(_item("emergency", "Infrastructure accessibility risk", None, worst, "proximity_screening",
                       "Straight-line distance to nearest " + ", ".join(parts), "", ["osm"]))
    n = f.get("flood.n500")
    items.append(_item("disruption", "Road and transport disruption indicator", n,
                       level_for(n, R["disruption_thresholds"]), "proximity_screening",
                       f"{int(n)} published flood or vulnerable points within 500 m that could affect approach roads"
                       if n is not None else "Outside the published flood dataset coverage", "points", ["flood"]))
    available = [i for i in items if i["available"]]
    overall = max((i["level"] for i in available), key=LEVELS.index, default=None)
    primary = [i for i in items if i["key"] in R["primary_for_cap"] and i["available"]]
    cap_level = max((i["level"] for i in primary), key=LEVELS.index, default=None)
    return dict(items=items, overall=overall, cap_level=cap_level,
                unavailable=[i["name"] for i in items if not i["available"]],
                note="Screening uses distance to published records and mapped infrastructure. "
                     "No predictive flood model or validated forecast is used.")


def adjust(score, risk: dict) -> dict:
    caps = R["score_caps"]
    lvl = risk.get("cap_level")
    cap = caps.get(lvl) if lvl in caps else None
    if score is None:
        return dict(score=None, capped=False, cap=cap, reason=None)
    if cap is not None and score > cap:
        drivers = [i["name"] for i in risk["items"] if i["key"] in R["primary_for_cap"] and i["level"] == lvl]
        return dict(score=rnd(cap), capped=True, cap=cap, level=lvl,
                    reason=f"{lvl} {', '.join(d.lower() for d in drivers)} limits the rating to {cap:.1f}")
    return dict(score=rnd(score), capped=False, cap=cap, level=lvl, reason=None)
