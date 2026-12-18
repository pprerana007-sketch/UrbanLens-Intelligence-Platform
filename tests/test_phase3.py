"""Phase 3 unit and integration tests:
- Scoring Sensitivity & Transparency (Module I): effective weights summing to ~100,
  ±10% sensitivity bounds (min_score <= score <= max_score), scoring_version, timestamp,
  positive/negative/missing indicators separate from Data Confidence
- Water Infrastructure Honesty (Module F) & Parcel Due-Diligence Checklist (Module G)
- Data Health Dashboard Registry (Module K): full provenance fields & statuses
- UrbanLens AI Upgrade (Module N): GHS-POP 2025 vs Census 2011, ML models + SHAP,
  Valhalla vs straight-line fallback, zero hallucinated numbers
- Health Check & Bounds Validation (Module M)
"""
import atexit
import math
import os
import tempfile
import unittest
from datetime import datetime
from unittest.mock import patch

tmp = tempfile.TemporaryDirectory()
atexit.register(tmp.cleanup)
os.environ.setdefault("URBANLENS_DATA", tmp.name)
os.environ.pop("DATABASE_URL", None)

from fastapi.testclient import TestClient  # noqa: E402

from app import app  # noqa: E402
from urbanlens import assistant, db, scoring  # noqa: E402
from urbanlens.config import CONFIG  # noqa: E402

MG_ROAD = (12.9756, 77.6066)
KORAMANGALA = (12.9352, 77.6245)
TALAGATTAPURA = (12.8555, 77.5291)


class Phase3ScoringAndTransparencyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        cls.client.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.client.__exit__(None, None, None)

    def test_sensitivity_analysis_in_residential_and_commercial_assessments(self):
        for path in (
            f"/api/residential/assess?lat={MG_ROAD[0]}&lon={MG_ROAD[1]}&name=MG",
            f"/api/residential/assess?lat={TALAGATTAPURA[0]}&lon={TALAGATTAPURA[1]}&name=Talagattapura",
            f"/api/commercial/assess?lat={KORAMANGALA[0]}&lon={KORAMANGALA[1]}&category=restaurant&name=Koramangala",
            f"/api/commercial/assess?lat={KORAMANGALA[0]}&lon={KORAMANGALA[1]}&category=salon&name=Koramangala",
        ):
            res = self.client.get(path)
            self.assertEqual(res.status_code, 200, path)
            data = res.json()
            self.assertIn("sensitivity_analysis", data)
            sens = data["sensitivity_analysis"]
            self.assertEqual(sens["scoring_version"], CONFIG["version"])
            self.assertEqual(sens["perturbation_pct"], 10)
            datetime.fromisoformat(sens["assessed_at"])

            score = data["score"]
            self.assertIsNotNone(score)
            self.assertLessEqual(sens["min_score"], score)
            self.assertLessEqual(score, sens["max_score"])
            self.assertGreaterEqual(sens["max_delta"], 0.0)

            weights = sens["weights"]
            eff_sum = sum(w["effective_weight"] for w in weights)
            self.assertAlmostEqual(eff_sum, 100.0, delta=0.15)
            self.assertAlmostEqual(sens["effective_weight_sum"], eff_sum, places=2)
            self.assertEqual(round(sum(w["baseline_weight"] for w in weights), 2), 100.0)

            self.assertIn("strongest_positive_indicators", sens)
            self.assertIn("strongest_negative_indicators", sens)
            self.assertIn("missing_indicators", sens)
            self.assertIn("Data Confidence", sens["confidence_separation_note"])

    def test_sensitivity_handles_missing_data_renormalisation_and_rounding_edge_case(self):
        # Construct synthetic result where raw scores round slightly differently from overall
        r = scoring.residential(
            {
                "nearest.Healthcare": 500.0,
                "n1500.Healthcare": 6.0,
                "nearest.Pharmacies": 400.0,
                "nearest.Education": 500.0,
                "n1500.Education": 8.0,
                "nearest.Childcare": 1000.0,
                "nearest.Metro": 600.0,
                "n500.Bus stops": 4.0,
                "nearest.Rail stations": 1500.0,
                "air.aqi": 100.0,
                "n1000.Parks & play": 3.0,
                "nearest.Parks & play": 300.0,
                "n1500.Water bodies": 1.0,
                "water.line_m": 150.0,
                "nearest.Police": 1000.0,
                "nearest.Fire services": 2000.0,
                "n1000.Public facilities": 2.0,
                "flood.exposure": 1.2,
                "drain.buffer_class": 0.0,
                "nearest.Groceries": 300.0,
                "n1000.Groceries": 5.0,
                "n1000.Banks & ATMs": 4.0,
                "n1000.Food & drink": 10.0,
                "nearest.Fuel and charging": 1000.0,
                "pop.density": None,
                "pop.literacy": None,
            },
            include_sensitivity=True,
        )
        sens = r["sensitivity_analysis"]
        self.assertLessEqual(sens["min_score"], r["score"])
        self.assertLessEqual(r["score"], sens["max_score"])
        self.assertAlmostEqual(sens["effective_weight_sum"], 100.0, delta=0.1)
        missing_features = {m["feature"] for m in sens["missing_indicators"]}
        self.assertIn("pop.density", missing_features)
        self.assertIn("pop.literacy", missing_features)
        self.assertIn("road.density", missing_features)


class Phase3WaterDueDiligenceHealthTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        cls.client.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.client.__exit__(None, None, None)

    def test_water_infrastructure_honesty_in_residential_and_risk(self):
        res = self.client.get(f"/api/residential/assess?lat={MG_ROAD[0]}&lon={MG_ROAD[1]}").json()
        rk = self.client.get(f"/api/risk-analysis?lat={MG_ROAD[0]}&lon={MG_ROAD[1]}").json()
        for payload in (res, rk):
            water = payload["water_infrastructure"]
            self.assertEqual(water["mapped_pipeline_basis"], "proximity_screening")
            self.assertIsNotNone(water["mapped_pipeline_proximity_m"])
            expected = "Unverified — requires BWSSB / site confirmation"
            self.assertEqual(water["household_connection_status"], expected)
            self.assertEqual(water["supply_schedule_status"], expected)
            self.assertEqual(water["groundwater_status"], expected)

    def test_due_diligence_checklist_endpoint_and_official_links(self):
        res = self.client.get(f"/api/due-diligence/checklist?lat={KORAMANGALA[0]}&lon={KORAMANGALA[1]}")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertFalse(data["automated_verification_available"])
        self.assertIn("does NOT verify legal ownership", data["disclaimer"])
        self.assertIsNotNone(data["location"]["ward"])

        items = {item["key"]: item for item in data["items"]}
        expected_urls = {
            "bhoomi": "https://landrecords.karnataka.gov.in/",
            "rera": "https://rera.karnataka.gov.in/",
            "bda": "https://bdabangalore.org/",
            "eaasthi": "https://bbmpeaasthi.karnataka.gov.in/",
            "bwssb": "https://bwssb.karnataka.gov.in/",
        }
        self.assertEqual(set(items.keys()), set(expected_urls.keys()))
        for key, url in expected_urls.items():
            self.assertEqual(items[key]["url"], url)
            self.assertEqual(items[key]["status"], "Manual Verification Required")

    def test_data_health_registry_complete_provenance(self):
        res = self.client.get("/api/data-quality/datasets")
        self.assertEqual(res.status_code, 200)
        by_key = {d["key"]: d for d in res.json()}
        required_keys = {
            "osm", "places", "wards", "census2011", "ghs_pop_2025",
            "elevation", "flood", "drains", "water", "aqi", "ml_bundle", "heat",
        }
        self.assertTrue(required_keys.issubset(by_key.keys()))
        valid_statuses = {"active", "historical_baseline", "outdated_warning", "unavailable"}
        required_fields = ("name", "source", "licence", "published", "coverage", "resolution", "status", "limitations")
        for key, doc in by_key.items():
            for field in required_fields:
                self.assertIn(field, doc, f"{key} missing {field}")
            self.assertIn(doc["status"], valid_statuses, f"{key} invalid status {doc['status']}")

        self.assertEqual(by_key["census2011"]["status"], "historical_baseline")
        self.assertEqual(by_key["flood"]["status"], "outdated_warning")
        self.assertEqual(by_key["drains"]["status"], "outdated_warning")
        self.assertEqual(by_key["aqi"]["status"], "outdated_warning")
        self.assertEqual(by_key["heat"]["status"], "unavailable")
        self.assertFalse(by_key["heat"]["available"])
        self.assertEqual(by_key["ml_bundle"]["status"], "active")
        self.assertEqual(by_key["ghs_pop_2025"]["status"], "active")
        self.assertIn("built-up", by_key["ghs_pop_2025"]["limitations"].lower())

    def test_health_endpoint_and_bounds_validation(self):
        h = self.client.get("/api/health")
        self.assertEqual(h.status_code, 200)
        hdata = h.json()
        self.assertEqual(hdata["status"], "ok")
        self.assertTrue(hdata["database"]["connected"])
        self.assertTrue(hdata["ml_bundle"]["loaded"])
        self.assertEqual(hdata["ml_bundle"]["models"], 5)
        self.assertEqual(hdata["ml_bundle"]["n_cells"], 714)
        self.assertGreaterEqual(hdata["dataset_count"], 12)
        self.assertEqual(hdata["schema_version"], db.SCHEMA)

        # Out-of-bounds and invalid coordinates must return 422 (never 500)
        bad_urls = [
            "/api/due-diligence/checklist?lat=20.0&lon=77.6",
            "/api/due-diligence/checklist?lat=12.97&lon=90.0",
            "/api/due-diligence/checklist?lat=abc&lon=77.6",
            "/api/data-quality?lat=10.0&lon=77.6",
            "/api/ml/flood-susceptibility?lat=20.0&lon=77.6",
            "/api/ml/commercial-gap?lat=20.0&lon=77.6&category=restaurant",
            "/api/routing/route?from_lat=12.97&from_lon=77.6&to_lat=20.0&to_lon=77.6&mode=walk",
        ]
        for url in bad_urls:
            self.assertEqual(self.client.get(url).status_code, 422, url)

        # AI chat context bounds validation must return 422 (never 500)
        bad_chat = self.client.post(
            "/api/ai-assistant/chat",
            json={"question": "Is this location safe?", "context": {"lat": 25.0, "lon": 77.6}},
        )
        self.assertEqual(bad_chat.status_code, 422)
        bad_chat_str = self.client.post(
            "/api/ai-assistant/chat",
            json={"question": "Is this location safe?", "context": {"lat": "bad", "lon": 77.6}},
        )
        self.assertEqual(bad_chat_str.status_code, 422)


class Phase3AssistantTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        cls.client.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.client.__exit__(None, None, None)

    def test_assistant_includes_phase1_phase2_facts_and_strict_grounding(self):
        # Residential query
        res = self.client.post(
            "/api/ai-assistant/chat",
            json={"question": "What is the population growth and flood risk for Indiranagar?"},
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["mode"], "template")
        ok, bad = assistant.grounded(data["answer"], data["facts"])
        self.assertTrue(ok, f"Ungrounded numbers in residential reply: {bad}")

        ass = data["facts"]["assessment"]
        self.assertEqual(ass["population"]["dataset_key"], "ghs_pop_2025")
        self.assertIn("2011", ass["population"]["baseline_2011_label"])
        self.assertIsNotNone(ass["population"]["growth_2011_2025_pct"])
        self.assertEqual(ass["ml_insights"]["archetype_model"], "PCA+KMeans")
        self.assertEqual(ass["ml_insights"]["outlier_model"], "IsolationForest")
        self.assertIn("XGBoost", ass["ml_insights"]["flood_susceptibility_model"])
        self.assertIsNotNone(ass["ml_insights"]["flood_top_shap_driver"])
        self.assertIn(ass["access"]["routing_source"], ("valhalla_road_network", "osrm_road_network", "straight_line_fallback", "mixed"))

        self.assertIn("GHS-POP 2025", data["answer"])
        self.assertIn("XGBoost Flood Susceptibility", data["answer"])
        self.assertIn("distinct from historical BBMP flood records", data["answer"])

        # Commercial query (supported LightGBM market-gap category)
        comm = self.client.post(
            "/api/ai-assistant/chat",
            json={"question": "Should I open a restaurant in Koramangala?"},
        )
        self.assertEqual(comm.status_code, 200)
        cdata = comm.json()
        ok_c, bad_c = assistant.grounded(cdata["answer"], cdata["facts"])
        self.assertTrue(ok_c, f"Ungrounded numbers in commercial reply: {bad_c}")
        gap = cdata["facts"]["assessment"]["ml_insights"]["commercial_market_gap"]
        self.assertTrue(gap["supported"])
        self.assertEqual(gap["mapped_category"], "Food & drink")
        self.assertIn("LightGBM Market-Gap", cdata["answer"])

        # Access / routing query verifying road-network awareness when routing returns Valhalla
        fake_access = {
            "lat": MG_ROAD[0],
            "lon": MG_ROAD[1],
            "mode": "walk",
            "routing_source": "valhalla_road_network",
            "method": "valhalla_road_network",
            "is_fallback": False,
            "confidence_reduced": False,
            "confidence": "road_network",
            "label": "Road Network (OSM/Valhalla)",
            "note": "All routes computed on OpenStreetMap road networks via Valhalla (cached in SQLite).",
            "facilities": [
                {
                    "key": "metro",
                    "label": "Metro Station",
                    "category": "Metro",
                    "found": True,
                    "name": "MG Road",
                    "address": "",
                    "lat": 12.9755,
                    "lon": 77.6067,
                    "straight_line_distance_m": 15.0,
                    "road_distance_m": 42.0,
                    "travel_time_min": 0.5,
                    "coordinates": [[12.9756, 77.6066], [12.9755, 77.6067]],
                    "routing_source": "valhalla_road_network",
                    "method": "valhalla_road_network",
                    "is_fallback": False,
                    "confidence_reduced": False,
                    "cached": True,
                }
            ],
        }
        with patch("urbanlens.assistant.routing.nearest_access", return_value=fake_access):
            acc_res = self.client.post(
                "/api/ai-assistant/chat",
                json={"question": "How is walking access and metro commute at MG Road?", "context": {"lat": MG_ROAD[0], "lon": MG_ROAD[1], "name": "MG Road"}},
            ).json()
        self.assertEqual(acc_res["facts"]["assessment"]["access"]["routing_source"], "valhalla_road_network")
        self.assertIn("OSM/Valhalla road network", acc_res["answer"])
        ok_a, bad_a = assistant.grounded(acc_res["answer"], acc_res["facts"])
        self.assertTrue(ok_a, f"Ungrounded numbers in access reply: {bad_a}")


if __name__ == "__main__":
    unittest.main()
