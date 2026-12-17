"""Unit and integration tests for the intelligence engines.

Synthetic feature sets have hand-computed expected results so the scoring
method can be checked independently of the bundled data.
"""
import math
import os
import tempfile
import unittest
from unittest.mock import patch

tmp = tempfile.TemporaryDirectory()
os.environ.setdefault("URBANLENS_DATA", tmp.name)
os.environ.pop("DATABASE_URL", None)

import httpx  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from urbanlens import assistant, catchment, confidence, geo, grid, intel, risk, scenarios, scoring  # noqa: E402
from urbanlens.config import CONFIG, validate  # noqa: E402
from urbanlens.features import BUNDLED, LIVE_ONLY, RADII, point_features  # noqa: E402

MG_ROAD = (12.9756, 77.6066)
KORAMANGALA = (12.9352, 77.6245)


def ideal_features():
    """Features that should score 10 on every residential indicator."""
    f = {}
    for c in BUNDLED:
        f[f"nearest.{c}"] = 0.0
        for r in RADII:
            f[f"n{r}.{c}"] = 100.0
    for c in LIVE_ONLY:
        f[f"nearest.{c}"] = 0.0
        for r in RADII:
            f[f"n{r}.{c}"] = 100.0
    f.update({"pois.n300": 100.0, "pois.n500": 100.0, "road.density": 30.0, "road.arterial_m": 0.0,
              "flood.exposure": 0.0, "flood.flood_prone_exposure": 0.0, "flood.waterlogging_exposure": 0.0,
              "flood.n500": 0.0, "drain.buffer_class": 0.0, "water.line_m": 0.0, "air.aqi": 30.0,
              "air.station_m": 100.0, "pop.density": 15000.0, "pop.literacy": 95.0, "pop.r500": 20000,
              "pop.r1000": 80000, "workers.r1000": 40000, "households.r1000": 20000, "pop.coverage": 1.0})
    return f


class Normalisation(unittest.TestCase):
    def test_known_values(self):
        n = scoring.normalize
        self.assertEqual(n(400, {"type": "decay", "full": 500, "zero": 3000}), 10)
        self.assertAlmostEqual(n(1750, {"type": "decay", "full": 500, "zero": 3000}), 5.0)
        self.assertEqual(n(5000, {"type": "decay", "full": 500, "zero": 3000}), 0)
        self.assertAlmostEqual(n(3, {"type": "saturate", "target": 6}), 5.0)
        self.assertEqual(n(12, {"type": "saturate", "target": 6}), 10)
        self.assertAlmostEqual(n(2.8, {"type": "exp_penalty", "scale": 2.8}), 10 / math.e)
        self.assertAlmostEqual(n(150, {"type": "range", "best": 50, "worst": 250}), 5.0)
        self.assertAlmostEqual(n(75, {"type": "range", "best": 90, "worst": 60}), 5.0)
        self.assertAlmostEqual(n(5500, {"type": "band", "points": [[3000, 6], [8000, 10]]}), 8.0)
        self.assertEqual(n(1, {"type": "map", "values": {"0": 10, "1": 5}}), 5)
        self.assertIsNone(n(None, {"type": "decay", "full": 1, "zero": 2}))

    def test_bands_are_out_of_ten(self):
        self.assertEqual(scoring.band(9.0)["label"], "Excellent suitability")
        self.assertEqual(scoring.band(8.9)["label"], "Very good suitability")
        self.assertEqual(scoring.band(5.0)["label"], "Average suitability")
        self.assertEqual(scoring.band(2.9)["label"], "Very poor suitability")

    def test_config_validation(self):
        validate(CONFIG)
        bad = {**CONFIG, "residential": {**CONFIG["residential"], "parameters": CONFIG["residential"]["parameters"][:-1]}}
        with self.assertRaises(ValueError):
            validate(bad)


class Residential(unittest.TestCase):
    def test_ideal_scores_ten(self):
        r = scoring.residential(ideal_features())
        self.assertEqual(r["score"], 10.0)
        self.assertEqual(r["coverage"], 1.0)
        self.assertAlmostEqual(sum(p["contribution"] for p in r["parameters"]), 10.0, places=1)

    def test_weighted_aggregation_known_result(self):
        f = ideal_features()
        # Flood parameter: exposure at e^-1 (3.679) x 0.75 + buffer 10 x 0.25 = 5.259
        f["flood.exposure"] = 2.8
        r = scoring.residential(f)
        flood = next(p for p in r["parameters"] if p["key"] == "flood")
        self.assertAlmostEqual(flood["score"], round(0.75 * 10 / math.e + 2.5, 1), places=1)
        # Overall: 0.8 x 10 + 0.2 x 5.259 = 9.05
        self.assertAlmostEqual(r["score"], 9.1, places=1)

    def test_missing_data_is_not_zero(self):
        f = ideal_features()
        f["pop.density"] = f["pop.literacy"] = None  # whole neighbourhood parameter missing
        f["road.density"] = None                     # 20% of transport missing
        r = scoring.residential(f)
        params = {p["key"]: p for p in r["parameters"]}
        self.assertEqual(params["neighbourhood"]["status"], "insufficient")
        self.assertIsNone(params["neighbourhood"]["score"])
        self.assertEqual(params["transport"]["score"], 10.0)   # renormalised, not reduced
        self.assertEqual(r["score"], 10.0)                     # weights renormalised
        self.assertAlmostEqual(r["coverage"], (95 - 15 * 0.2) / 100, places=3)
        self.assertIn("neighbourhood", r["insufficient"])
        self.assertAlmostEqual(params["healthcare"]["effective_weight"], 15 / 95 * 100, places=1)


class Commercial(unittest.TestCase):
    def test_categories_use_their_own_weights(self):
        f, _ = point_features(*MG_ROAD)
        pharm = scoring.commercial(f, "pharmacy")
        office = scoring.commercial(f, "office")
        self.assertEqual(pharm["weights"]["demand"], 25)
        self.assertEqual(office["weights"]["connectivity"], 30)
        self.assertNotEqual(pharm["score"], office["score"])
        self.assertEqual(pharm["competitors"], ["Pharmacies"])

    def test_competition_lowers_score_and_live_only_is_unknown(self):
        f = ideal_features()
        f.update({f"n500.Pharmacies": 0.0})
        low = scoring.commercial(f, "pharmacy")
        f["n500.Pharmacies"] = 12.0
        high = scoring.commercial(f, "pharmacy")
        self.assertGreater(low["score"], high["score"])
        self.assertEqual(high["competition_level"]["level"], "Very High")
        g = ideal_features()
        g["n500.Salons & beauty"] = None
        salon = scoring.commercial(g, "salon")
        self.assertIn("competition", salon["insufficient"])
        self.assertIsNone(salon["opportunity"]["score"])

    def test_all_scores_on_ten_point_scale(self):
        f, _ = point_features(*MG_ROAD)
        for key in CONFIG["commercial"]["categories"]:
            r = scoring.commercial(f, key)
            if r["score"] is not None:
                self.assertTrue(0 <= r["score"] <= 10)
            for p in r["parameters"]:
                if p["score"] is not None:
                    self.assertTrue(0 <= p["score"] <= 10)


class RiskAndConfidence(unittest.TestCase):
    def test_risk_cap_is_applied(self):
        f = ideal_features()
        f["flood.flood_prone_exposure"] = 5.0
        rk = risk.assess(f, {"air": None})
        self.assertEqual(rk["cap_level"], "Very High")
        adj = risk.adjust(9.4, rk)
        self.assertTrue(adj["capped"])
        self.assertEqual(adj["score"], CONFIG["risk"]["score_caps"]["Very High"])
        self.assertEqual(risk.adjust(3.0, rk)["score"], 3.0)

    def test_evidence_types_are_labelled(self):
        f, ev = point_features(*KORAMANGALA)
        rk = risk.assess(f, ev)
        bases = {i["key"]: i["basis"] for i in rk["items"]}
        self.assertEqual(bases["flood"], "proximity_screening")
        self.assertEqual(bases["air"], "historical_observation")
        self.assertFalse(any(b in ("model_prediction", "validated_forecast") for b in bases.values()))
        self.assertIn("Urban heat exposure", rk["unavailable"])

    def test_confidence_is_separate_and_drops_with_missing_data(self):
        f = ideal_features()
        full = confidence.assess(scoring.residential(f), f)
        g = dict(f, **{"pop.density": None, "pop.literacy": None, "pop.coverage": 0.0, "air.aqi": None, "air.station_m": None})
        part = confidence.assess(scoring.residential(g), g)
        self.assertEqual(scoring.residential(g)["score"], 10.0)
        self.assertLess(part["score"], full["score"])
        self.assertLess(full["score"], 10)


class SpatialAndGrid(unittest.TestCase):
    def test_utm_known_point(self):
        x, y = geo.to_utm(12.9716, 77.5946)
        self.assertAlmostEqual(x, 781481.020, places=2)   # pyproj EPSG:32643
        self.assertAlmostEqual(y, 1435426.407, places=2)
        lat, lon = geo.from_utm(x, y)
        self.assertAlmostEqual(lat, 12.9716, places=7)

    def test_polygon_clip_area(self):
        sq = geo.square(0, 0, 100)
        self.assertAlmostEqual(geo.overlap_area([geo.square(50, 50, 100)], sq), 2500)
        c = geo.circle(0, 0, 100, 360)
        self.assertAlmostEqual(geo.ring_area(c), math.pi * 100 ** 2, delta=10)

    def test_population_outside_census_is_unavailable(self):
        from urbanlens import features as feat_mod
        # Outside BBMP 2011 & GBA boundaries: Census-derived fields remain unavailable,
        # while GHS-POP 2025 covers the Bengaluru raster bbox; falling back to Census 2011 returns None.
        f, ev = point_features(12.80, 77.45)
        self.assertIsNone(f["workers.r1000"])
        self.assertIsNone(f["pop.literacy"])
        self.assertIsNone(f["pop.density"])
        self.assertIsNone(f["pop.growth_2011_2025"])
        self.assertIsNone(f["flood.exposure"])
        self.assertEqual(ev["population"][1000]["coverage_2011"], 0.0)
        with patch.object(feat_mod, "ghs_raster", return_value=None), patch.object(feat_mod, "ghs_wards_by_id", return_value={}):
            f_2011, _ = point_features(12.80, 77.45)
            self.assertIsNone(f_2011["pop.r1000"])
        # Outside the Bengaluru GHS-POP raster bounds entirely -> None
        f_far, _ = point_features(12.50, 77.00)
        self.assertIsNone(f_far["pop.r1000"])
        inside, ev = point_features(*MG_ROAD)
        self.assertGreater(inside["pop.r1000"], 0)
        self.assertEqual(ev["population"][1000]["coverage"], 1.0)

    def test_grid_cell_equals_point_assessment(self):
        cells = grid.cells()
        self.assertGreater(len(cells), 600)
        c = cells[len(cells) // 2]
        f, _ = point_features(c["lat"], c["lon"])
        self.assertEqual(scoring.residential(f)["score"], scoring.residential(c["features"])["score"])
        row = next(r for r in grid.scored("pharmacy") if r["id"] == c["id"])
        self.assertEqual(row["residential"], scoring.residential(f)["score"])
        total = sum(x["features"]["cell.population"] or 0 for x in cells)
        self.assertGreater(total, 6_000_000)   # most of the 8.44M 2011 population sits in GBA cells

    def test_ranking_and_separation(self):
        res = intel.select_sites("residential", min_coverage=0.6)
        scores = [r["score"] for r in res["results"]]
        self.assertEqual(scores, sorted(scores, reverse=True))
        for i, a in enumerate(res["results"]):
            for b in res["results"][i + 1:]:
                self.assertGreaterEqual(intel._dist(a, b), 2000)
        heavy = intel.select_sites("residential", importance={"flood": 5, "healthcare": 0})
        self.assertGreater(heavy["weights"]["flood"], CONFIG["residential"]["parameters"][5]["weight"])
        self.assertEqual(heavy["weights"]["healthcare"], 0)

    def test_opportunity_finder_excludes_low_coverage(self):
        o = intel.opportunities(*MG_ROAD)
        self.assertLessEqual(len(o["top"]), 5)
        self.assertTrue(all(r["coverage"] >= 0.7 for r in o["ranked"]))
        self.assertIn("Salon and beauty services", [r["name"] for r in o["insufficient"]])


class Scenarios(unittest.TestCase):
    def test_recalculation_not_point_addition(self):
        f, _ = point_features(*KORAMANGALA)
        f["nearest.Healthcare"] = 4000.0
        for r in RADII:
            f[f"n{r}.Healthcare"] = 0.0
        base = scoring.residential(f)
        f2, _, _ = scenarios.apply(f, [dict(type="new_hospital", distance_m=400)])
        sim = scoring.residential(f2)
        hp = lambda r: next(p for p in r["parameters"] if p["key"] == "healthcare")["score"]  # noqa: E731
        self.assertEqual(f2["nearest.Healthcare"], 400)
        self.assertEqual(f2["n500.Healthcare"], 1)
        self.assertGreater(hp(sim), hp(base))
        self.assertGreater(sim["score"], base["score"])
        self.assertLessEqual(sim["score"], 10)

    def test_flood_reductions_do_not_double_count(self):
        f = ideal_features()
        f["flood.exposure"] = 10.0
        both, notes, _ = scenarios.apply(f, [dict(type="drainage", level=1), dict(type="flood_reduction", percent=80)])
        # 1-(1-0.6)(1-0.8)=0.92, capped at 0.85
        self.assertAlmostEqual(both["flood.exposure"], 1.5, places=3)
        twice, _, _ = scenarios.apply(f, [dict(type="new_hospital", distance_m=500), dict(type="new_hospital", distance_m=900)])
        self.assertEqual(twice["nearest.Healthcare"], 0.0)   # distance keeps best value

    def test_invalid_scenario_rejected(self):
        with self.assertRaises(ValueError):
            scenarios.apply({}, [dict(type="teleport")])


class Catchment(unittest.TestCase):
    def test_fallback_is_labelled(self):
        with patch("urbanlens.catchment._route", side_effect=httpx.ConnectError("offline")):
            c = catchment.catchments(*MG_ROAD, "residential")
        self.assertEqual(c["method"], "straight_line")
        self.assertIn("not travel times", c["note"])
        self.assertTrue(all("straight-line" in x["label"] for x in c["catchments"]))
        areas = [x["area_km2"] for x in c["catchments"]]
        self.assertAlmostEqual(areas[1], math.pi * 0.8 ** 2, delta=0.05)

    def test_network_polygon_used_when_available(self):
        lat, lon = MG_ROAD
        d = 0.004
        square = [[[lon - d, lat - d], [lon + d, lat - d], [lon + d, lat + d], [lon - d, lat + d], [lon - d, lat - d]]]
        with patch("urbanlens.catchment._route", return_value=square):
            c = catchment.catchments(lat, lon, "commercial")
        self.assertEqual(c["method"], "network")
        self.assertGreater(c["catchments"][0]["population"], 0)


class Assistant(unittest.TestCase):
    def test_guard_rejects_invented_numbers(self):
        facts = {"assessment": {"score": 7.4, "confidence": 6.1}}
        self.assertTrue(assistant.grounded("It rates 7.4 out of 10 with confidence 6.1.", facts)[0])
        ok, bad = assistant.grounded("It rates 7.4 and has 52 hospitals.", facts)
        self.assertFalse(ok)
        self.assertIn("52", bad)

    def test_intents(self):
        self.assertEqual(assistant.intent("Where should I open a pharmacy?"), "site")
        self.assertEqual(assistant.intent("Compare Jayanagar and Whitefield for a restaurant"), "compare")
        self.assertEqual(assistant.intent("Why is the residential score low?"), "why")
        self.assertEqual(assistant.find_category("best spot for a gym"), "fitness")


class Api(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from app import app
        cls.client = TestClient(app)
        cls.client.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.client.__exit__(None, None, None)

    def test_assessment_endpoints(self):
        q = f"lat={MG_ROAD[0]}&lon={MG_ROAD[1]}"
        r = self.client.get(f"/api/residential/assess?{q}&name=MG").json()
        self.assertTrue(0 <= r["score"] <= 10)
        self.assertIn("assessment_id", r)
        self.assertIn("contributions", r["explanation"])
        c = self.client.get(f"/api/commercial/assess?{q}&category=restaurant").json()
        self.assertEqual(c["result"]["category"], "restaurant")
        self.assertEqual(self.client.get(f"/api/commercial/assess?{q}&category=casino").status_code, 422)
        self.assertEqual(self.client.get("/api/residential/assess?lat=20&lon=77.6").status_code, 422)
        for path in (f"/api/residential/report.pdf?{q}", f"/api/commercial/report.pdf?{q}&category=pharmacy",
                     f"/api/business-opportunities/report.pdf?{q}", "/api/grid-intelligence/report.pdf"):
            res = self.client.get(path)
            self.assertEqual(res.status_code, 200, path)
            self.assertTrue(res.content.startswith(b"%PDF"), path)

    def test_grid_risk_scenario_compare_ai(self):
        lay = self.client.get("/api/grid-intelligence/layer?name=opportunity&category=pharmacy").json()
        self.assertGreater(len(lay["cells"]), 600)
        cell = self.client.get(f"/api/grid-intelligence/cell/{lay['cells'][5]['id']}").json()
        self.assertIn("neighbours", cell)
        self.assertEqual(self.client.get("/api/grid-intelligence/layer?name=bogus").status_code, 422)
        rk = self.client.get(f"/api/risk-analysis?lat={KORAMANGALA[0]}&lon={KORAMANGALA[1]}").json()
        self.assertIn(rk["risk"]["overall"], CONFIG["risk"]["levels"])
        sim = self.client.post("/api/scenarios/simulate", json=dict(lat=KORAMANGALA[0], lon=KORAMANGALA[1], kind="residential",
                               scenarios=[dict(type="drainage", level=1)], save=True)).json()
        self.assertTrue(sim["hypothetical"])
        self.assertGreaterEqual(sim["simulated"]["score"], sim["original"]["score"])
        self.assertEqual(len(self.client.get("/api/scenarios/saved").json()), 1)
        body = dict(locations=[dict(name="MG Road", lat=MG_ROAD[0], lon=MG_ROAD[1]),
                               dict(name="Koramangala", lat=KORAMANGALA[0], lon=KORAMANGALA[1]),
                               dict(name="Yelahanka", lat=13.1007, lon=77.5963)], category="restaurant")
        cmp = self.client.post("/api/comparison", json=body).json()
        self.assertEqual(len(cmp["locations"]), 3)
        self.assertIn(cmp["winners"]["residential"]["winner"], ["MG Road", "Koramangala", "Yelahanka"])
        self.assertTrue(self.client.post("/api/comparison/report.pdf", json=body).content.startswith(b"%PDF"))
        rec = self.client.post("/api/recommendations", json=dict(kind="commercial", category="pharmacy",
                                                                    importance={"demand": 4})).json()
        self.assertEqual(len(rec["results"]), 5)
        ai = self.client.post("/api/ai-assistant/chat", json=dict(question="Is Jayanagar suitable for a family?")).json()
        self.assertEqual(ai["mode"], "template")
        self.assertIn("Jayanagar", ai["answer"])
        self.assertIn("/10", ai["answer"])

    def test_saved_locations_and_metadata(self):
        r = self.client.post("/api/saved-locations", json=dict(name="Plot A", lat=12.93, lon=77.62, notes="corner"))
        self.assertEqual(r.status_code, 201)
        rid = r.json()["id"]
        self.assertEqual(self.client.put(f"/api/saved-locations/{rid}", json=dict(notes="updated")).status_code, 200)
        self.assertEqual(self.client.get("/api/saved-locations").json()[0]["notes"], "updated")
        self.assertEqual(self.client.delete(f"/api/saved-locations/{rid}").status_code, 200)
        docs = self.client.get("/api/data-quality/datasets").json()
        self.assertIn("census2011", [d["key"] for d in docs])
        t = self.client.get("/api/trends").json()
        self.assertFalse(t["forecast"]["available"])
        self.assertTrue(all(a["status"] == "single observation (no trend)" for a in t["air"]))
        ov = self.client.get("/api/overview").json()
        self.assertGreater(ov["cells"], 600)


if __name__ == "__main__":
    unittest.main()
