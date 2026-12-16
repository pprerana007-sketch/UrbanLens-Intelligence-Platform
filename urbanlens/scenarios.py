"""What-If Location Simulator.

Scenarios change *raw features*, never scores. The full normalisation and
weighted model is then re-run. Rules that avoid double counting:
  * a new facility sets nearest distance to min(current, new) and adds one to
    each count radius it falls inside (saturating normalisers bound the effect);
  * flood-related reductions combine multiplicatively, 1-(1-a)(1-b), and are
    capped by ``combined_flood_reduction_cap``;
  * each feature is modified once per scenario set; repeated distance changes
    keep the best value instead of adding points.
All outputs are hypothetical.
"""
from __future__ import annotations

from copy import deepcopy

from .config import CONFIG
from .features import NOT_DESTINATIONS, RADII

S = CONFIG["scenarios"]

TYPES = {
    "new_hospital": dict(kind="residential", label="Introduce a new hospital or clinic", category="Healthcare"),
    "new_school": dict(kind="residential", label="Introduce a new school", category="Education"),
    "transport": dict(kind="both", label="Improve public transport (metro station / bus stops)"),
    "drainage": dict(kind="both", label="Improve drainage infrastructure"),
    "flood_reduction": dict(kind="both", label="Reduce flood vulnerability"),
    "green_space": dict(kind="residential", label="Add a park or green space", category="Parks & play"),
    "water": dict(kind="residential", label="Extend water infrastructure"),
    "new_competitor": dict(kind="commercial", label="A new competitor opens"),
    "road": dict(kind="commercial", label="Improve road connectivity / frontage"),
    "catchment": dict(kind="commercial", label="Increase residential catchment"),
    "office_cluster": dict(kind="commercial", label="New office cluster"),
    "parking": dict(kind="commercial", label="Improve parking availability"),
}


def add_facility(f: dict, category: str, distance: float, count: int = 1, notes=None):
    key = f"nearest.{category}"
    if f.get(f"n{RADII[0]}.{category}") is None and f.get(key) is None:
        # baseline unavailable: we know only the simulated facilities
        for r in RADII:
            f[f"n{r}.{category}"] = 0.0
        if notes is not None:
            notes.append(f"Baseline {category.lower()} data was unavailable; the simulation counts only the added facilities.")
    cur = f.get(key)
    f[key] = distance if cur is None else min(cur, distance)
    for r in RADII:
        if distance <= r:
            f[f"n{r}.{category}"] = (f.get(f"n{r}.{category}") or 0.0) + count
    if category not in NOT_DESTINATIONS:
        for r in (300, 500):
            if distance <= r:
                f[f"pois.n{r}"] = (f.get(f"pois.n{r}") or 0.0) + count


def apply(features: dict, scenarios: list[dict], competitor_category: str | None = None):
    f = deepcopy(features)
    notes, changed = [], []
    flood_cuts = []
    for sc in scenarios:
        t = sc.get("type")
        if t not in TYPES:
            raise ValueError(f"Unknown scenario type {t}")
        d = float(sc.get("distance_m", 500))
        n = int(sc.get("count", 1))
        if not (0 <= d <= 8000) or not (0 <= n <= 50):
            raise ValueError("Distance must be 0-8000 m and count 0-50")
        if t in ("new_hospital", "new_school", "green_space"):
            add_facility(f, TYPES[t]["category"], d, n, notes)
        elif t == "transport":
            if sc.get("metro_distance_m") is not None:
                add_facility(f, "Metro", float(sc["metro_distance_m"]), 1, notes)
            if int(sc.get("bus_stops", 0)):
                add_facility(f, "Bus stops", float(sc.get("bus_distance_m", 300)), int(sc["bus_stops"]), notes)
        elif t == "drainage":
            flood_cuts.append(S["drainage_improvement_max_reduction"] * min(1.0, max(0.0, float(sc.get("level", 1)))))
        elif t == "flood_reduction":
            flood_cuts.append(min(S["flood_mitigation_max_reduction"], max(0.0, float(sc.get("percent", 30)) / 100)))
        elif t == "water":
            cur = f.get("water.line_m")
            if cur is None:
                notes.append("Water-line baseline unavailable here; simulated distance used.")
            f["water.line_m"] = d if cur is None else min(cur, d)
        elif t == "new_competitor":
            if not competitor_category:
                raise ValueError("Choose a business category with mapped competitors")
            add_facility(f, competitor_category, d, n, notes)
        elif t == "road":
            if sc.get("arterial_m") is not None:
                if f.get("road.arterial_m") is None:
                    notes.append("Road frontage was unscored in the baseline; the simulation adds that parameter.")
                f["road.arterial_m"] = min(f.get("road.arterial_m") or 1e9, float(sc["arterial_m"]))
            if sc.get("road_density") is not None:
                if f.get("road.density") is None:
                    notes.append("Road density was unavailable in the baseline; the simulation adds it.")
                f["road.density"] = max(f.get("road.density") or 0.0, float(sc["road_density"]))
        elif t == "catchment":
            pct = max(-50.0, min(200.0, float(sc.get("percent", 20)))) / 100
            for k in ("pop.r500", "pop.r1000", "workers.r1000", "households.r1000", "pop.density"):
                if f.get(k) is not None:
                    f[k] = round(f[k] * (1 + pct), 1)
            if f.get("pop.r1000") is None:
                notes.append("Population baseline unavailable here, so catchment growth has no effect.")
        elif t == "office_cluster":
            add_facility(f, "Employment hubs", d, n, notes)
            if f.get("n1000.Offices") is not None or sc.get("count_as_offices"):
                add_facility(f, "Offices", d, n, notes)
            jobs = float(sc.get("daytime_workers", 0))
            if jobs and d <= 1000 and f.get("workers.r1000") is not None:
                f["workers.r1000"] += jobs
                notes.append("Daytime workers are added to the Census resident-worker count as a simplification.")
        elif t == "parking":
            add_facility(f, "Parking", min(d, 500), n, notes)
        changed.append(TYPES[t]["label"])
    if flood_cuts:
        keep = 1.0
        for c in flood_cuts:
            keep *= 1 - c
        cut = min(S["combined_flood_reduction_cap"], 1 - keep)
        for k in ("flood.exposure", "flood.flood_prone_exposure", "flood.waterlogging_exposure"):
            if f.get(k) is not None:
                f[k] = round(f[k] * (1 - cut), 3)
        if f.get("flood.exposure") is None:
            notes.append("Location is outside flood dataset coverage; flood scenarios have no effect.")
        else:
            notes.append(f"Combined flood-exposure reduction {round(cut * 100)}% (capped at "
                         f"{round(S['combined_flood_reduction_cap'] * 100)}%; drain buffers are unchanged).")
    return f, notes, changed
