"""Phase 2 unit and integration tests:
- Copernicus GHS-POP 2025 coverage across all 369 GBA wards, no stale worldpop2025 rows,
  matched-footprint growth calculation, and Census 2011 fallback/literacy/workers handling
- Copernicus GLO-30 DEM terrain & elevation layer (714 cells, realistic Bengaluru elevation & slope)
- Programmatic anti-leakage assertions for Flood Susceptibility (XGBoost) & Commercial Market-Gap (LightGBM)
- Spatial Block CV metrics, non-empty SHAP drivers, and FastAPI endpoint contracts
"""
import atexit
import gzip
import json
import math
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

tmp = tempfile.TemporaryDirectory()
atexit.register(tmp.cleanup)
os.environ.setdefault("URBANLENS_DATA", tmp.name)
os.environ.pop("DATABASE_URL", None)

from fastapi.testclient import TestClient  # noqa: E402

from app import app  # noqa: E402
from scripts import train_ml  # noqa: E402
from urbanlens import datasets, features, grid, ml, population  # noqa: E402
from urbanlens.config import CONFIG  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
MG_ROAD = (12.9756, 77.6066)
KORAMANGALA = (12.9352, 77.6245)
TALAGATTAPURA = (12.8555, 77.5291)  # Inside GBA 2025, sparse/zero Census 2011 coverage


class GHSPop2025Tests(unittest.TestCase):
    def test_ghs_wards_and_grid_artifacts_and_no_stale_worldpop(self):
        wards = population.load_ghs_wards()
        self.assertEqual(len(wards), 369)
        total_pop = sum(w["population"] for w in wards)
        self.assertGreater(total_pop, 12_500_000)
        self.assertLess(total_pop, 14_500_000)

        rast = population.load_ghs_grid()
        self.assertIsNotNone(rast)
        self.assertEqual(rast["dataset_key"], "ghs_pop_2025")
        self.assertEqual(rast["epoch"], 2025)
        self.assertEqual(rast["published"], "2023-05-01")

        # Verify committed population_epochs.json.gz has no worldpop2025
        with gzip.open(population.EPOCHS_PATH, "rt", encoding="utf-8") as fh:
            eps = json.load(fh)
        keys = [e["dataset_key"] for e in eps]
        self.assertEqual(keys, ["ghs_pop_2025"])

        # Verify project SQLite DB (if present) has only census2011 and ghs_pop_2025
        proj_db = ROOT / "data" / "urbanlens.sqlite3"
        if proj_db.exists():
            conn = sqlite3.connect(proj_db)
            try:
                db_keys = {
                    r[0]
                    for r in conn.execute("SELECT DISTINCT dataset_key FROM population_indicators").fetchall()
                }
                self.assertEqual(db_keys, {"census2011", "ghs_pop_2025"})
                self.assertNotIn("worldpop2025", db_keys)
            finally:
                conn.close()

    def test_ghs_features_matched_growth_and_fallbacks(self):
        f_mg, ev_mg = features.point_features(*MG_ROAD)
        self.assertIsNotNone(f_mg["pop.r500"])
        self.assertIsNotNone(f_mg["pop.r1000"])
        self.assertIsNotNone(f_mg["pop.density"])
        self.assertIsNotNone(f_mg["pop.literacy"])
        self.assertIsNotNone(f_mg["workers.r1000"])
        self.assertIsNotNone(f_mg["pop.growth_2011_2025"])
        self.assertIsNotNone(f_mg["pop.growth_cagr_2011_2025"])

        # Matched footprint check: verify growth matches exact 1 km matched-footprint values
        matched = ev_mg["population"][1000]["matched_footprint"]
        expected_growth = population.compute_growth_rate(matched["pop_2011"], 2011, matched["pop_2025"], 2025)
        self.assertAlmostEqual(f_mg["pop.growth_2011_2025"], expected_growth["percent_change"], places=2)
        self.assertAlmostEqual(f_mg["pop.growth_cagr_2011_2025"], expected_growth["cagr_pct"], places=2)

        # Outer GBA point outside 2011 BBMP limits: GHS-POP 2025 populated, workers/literacy None
        f_out, _ = features.point_features(*TALAGATTAPURA)
        self.assertGreater(f_out["pop.r1000"], 0)
        self.assertIsNotNone(f_out["pop.density"])
        self.assertIsNone(f_out["workers.r1000"])
        self.assertIsNone(f_out["pop.literacy"])
        self.assertIsNone(f_out["pop.growth_2011_2025"])

        # Graceful fallback to Census 2011 if GHS-POP 2025 artifacts are missing
        with patch.object(features, "ghs_raster", return_value=None), patch.object(features, "ghs_wards_by_id", return_value={}):
            f_fb, ev_fb = features.point_features(*MG_ROAD)
            self.assertEqual(ev_fb["population"][1000]["source"], "census2011")
            self.assertIsNone(f_fb["pop.growth_2011_2025"])
            self.assertGreater(f_fb["pop.r1000"], 0)


class ElevationLayerTests(unittest.TestCase):
    def test_elevation_artifact_and_realistic_bengaluru_values(self):
        elev_path = ROOT / "urbanlens" / "public" / "elevation.json.gz"
        self.assertTrue(elev_path.exists())
        with gzip.open(elev_path, "rt", encoding="utf-8") as fh:
            payload = json.load(fh)
        cells = payload["cells"]
        self.assertEqual(len(cells), 714)

        for cid, rec in cells.items():
            self.assertTrue(650.0 <= rec["elevation_m"] <= 1050.0, f"Unrealistic elevation in {cid}: {rec['elevation_m']}")
            self.assertTrue(650.0 <= rec["elevation_min_m"] <= rec["elevation_m"], f"Bad min elev in {cid}")
            self.assertTrue(0.0 <= rec["slope_deg"] <= 35.0, f"Unrealistic slope (check deg->m) in {cid}: {rec['slope_deg']}")
            self.assertTrue(-60.0 <= rec["relative_elevation_m"] <= 60.0, f"Bad rel elev in {cid}")

        self.assertIn("elevation", datasets.REGISTRY)
        self.assertTrue(datasets.REGISTRY["elevation"]["available"])

        # Graceful None fallback when elevation layer is missing
        with patch.object(features, "elevation_by_cell", return_value={}):
            f_no_el, _ = features.point_features(*MG_ROAD)
            self.assertIsNone(f_no_el["elevation_m"])
            self.assertIsNone(f_no_el["slope_deg"])
            self.assertIsNone(f_no_el["relative_elevation_m"])


class SupervisedMLTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        cls.client.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.client.__exit__(None, None, None)

    def test_anti_leakage_assertions(self):
        train_ml.assert_no_flood_leakage(train_ml.FLOOD_FEATURES)
        with self.assertRaises(AssertionError):
            train_ml.assert_no_flood_leakage(train_ml.FLOOD_FEATURES[:-1] + ["flood.exposure"])
        with self.assertRaises(AssertionError):
            train_ml.assert_no_flood_leakage(train_ml.FLOOD_FEATURES[:-1] + ["score.residential_adjusted"])

        for cat in train_ml.COMMERCIAL_TARGETS:
            feats = train_ml.commercial_feature_list(cat, include_growth=True)
            train_ml.assert_no_commercial_leakage(cat, feats)
            with self.assertRaises(AssertionError):
                train_ml.assert_no_commercial_leakage(cat, feats + [f"n1000.{cat}"])
            with self.assertRaises(AssertionError):
                train_ml.assert_no_commercial_leakage(cat, feats + ["score.commercial"])
            with self.assertRaises(AssertionError):
                train_ml.assert_no_commercial_leakage(cat, feats + ["pois.n500"])

    def test_spatial_cv_metrics_and_shap_drivers(self):
        summary = ml.get_ml_summary()
        self.assertIn("flood_susceptibility", summary)
        self.assertIn("commercial_market_gap", summary)

        fs = summary["flood_susceptibility"]
        self.assertEqual(fs["n_pos"] + fs["n_neg"], 714)
        self.assertGreater(fs["roc_auc"], 0.5)
        self.assertTrue(0.0 <= fs["pr_auc"] <= 1.0)
        self.assertTrue(0.0 <= fs["brier_score"] <= 1.0)
        self.assertEqual(fs["feature_names"], train_ml.FLOOD_FEATURES)
        self.assertIn("Spatial Block CV", fs["cv_method"])

        cmg = summary["commercial_market_gap"]
        self.assertEqual(set(cmg.keys()), set(train_ml.COMMERCIAL_TARGETS))
        for cat, m in cmg.items():
            self.assertTrue(math.isfinite(m["r2"]))
            self.assertTrue(math.isfinite(m["mae"]))
            self.assertGreater(m["mean_actual"], 0.0)
            self.assertNotIn(f"n1000.{cat}", m["feature_names"])

        # Per-cell SHAP drivers populated
        sample_id = grid.cells()[len(grid.cells()) // 2]["id"]
        cell_fs = ml.get_flood_susceptibility_by_cell(sample_id)
        self.assertIsNotNone(cell_fs)
        self.assertEqual(len(cell_fs["top_drivers"]), 3)
        self.assertIn(cell_fs["band"], ("Low", "Moderate", "Elevated", "High"))
        self.assertFalse(cell_fs["real_time_forecast_available"])

    def test_phase2_api_endpoints_and_preservation(self):
        # Flood susceptibility endpoint
        rf = self.client.get(f"/api/ml/flood-susceptibility?lat={KORAMANGALA[0]}&lon={KORAMANGALA[1]}")
        self.assertEqual(rf.status_code, 200)
        fdata = rf.json()
        self.assertTrue(0.0 <= fdata["probability"] <= 1.0)
        self.assertIn(fdata["band"], ("Low", "Moderate", "Elevated", "High"))
        self.assertEqual(len(fdata["top_drivers"]), 3)
        self.assertFalse(fdata["real_time_forecast_available"])
        self.assertIn("elevation_m", fdata["terrain"])

        # Commercial market-gap endpoint (direct, grouped/domain proxies across all 12 categories, and invalid 400)
        rc = self.client.get(f"/api/ml/commercial-gap?lat={MG_ROAD[0]}&lon={MG_ROAD[1]}&category=restaurant")
        self.assertEqual(rc.status_code, 200)
        cdata = rc.json()
        self.assertTrue(cdata["supported"])
        self.assertEqual(cdata["mapped_category"], "Food & drink")
        self.assertIn(cdata["status"], ("Underserved Opportunity", "Balanced Market", "Saturated"))
        self.assertEqual(len(cdata["top_drivers"]), 3)
        self.assertIn("Never guarantees revenue", cdata["disclaimer"])

        rsup = self.client.get(f"/api/ml/commercial-gap?lat={MG_ROAD[0]}&lon={MG_ROAD[1]}&category=supermarket")
        self.assertEqual(rsup.status_code, 200)
        self.assertTrue(rsup.json()["supported"])
        self.assertEqual(rsup.json()["mapped_category"], "Groceries")

        rph = self.client.get(f"/api/ml/commercial-gap?lat={MG_ROAD[0]}&lon={MG_ROAD[1]}&category=pharmacy")
        self.assertEqual(rph.status_code, 200)
        self.assertTrue(rph.json()["supported"])
        self.assertEqual(rph.json()["mapped_category"], "Pharmacies")
        self.assertEqual(rph.json()["proxy_type"], "direct")

        for cat_key in CONFIG["commercial"]["categories"]:
            rcat = self.client.get(f"/api/ml/commercial-gap?lat={MG_ROAD[0]}&lon={MG_ROAD[1]}&category={cat_key}")
            self.assertEqual(rcat.status_code, 200, cat_key)
            cat_data = rcat.json()
            self.assertTrue(cat_data["supported"], cat_key)
            self.assertIn(cat_data["status"], ("Underserved Opportunity", "Balanced Market", "Saturated"))
            self.assertEqual(len(cat_data["top_drivers"]), 3, cat_key)
            self.assertIsNotNone(cat_data["expected_outlets"], cat_key)

        rbad = self.client.get(f"/api/ml/commercial-gap?lat={MG_ROAD[0]}&lon={MG_ROAD[1]}&category=casino")
        self.assertEqual(rbad.status_code, 400)

        # Grid layer flood_susceptibility & cell detail terrain
        lay = self.client.get("/api/grid-intelligence/layer?name=flood_susceptibility")
        self.assertEqual(lay.status_code, 200)
        ldata = lay.json()
        self.assertEqual(len(ldata["cells"]), 714)
        self.assertTrue(all(0.0 <= c["v"] <= 1.0 for c in ldata["cells"]))

        cell_id = ldata["cells"][0]["id"]
        det = self.client.get(f"/api/grid-intelligence/cell/{cell_id}").json()
        self.assertIn("terrain", det)
        self.assertIn("flood_susceptibility", det)
        self.assertIsNotNone(det["terrain"]["elevation_m"])

        # OpenAPI tags check
        openapi = self.client.get("/openapi.json").json()
        for path in ("/api/ml/flood-susceptibility", "/api/ml/commercial-gap"):
            self.assertIn("ML Intelligence", openapi["paths"][path]["get"]["tags"])


if __name__ == "__main__":
    unittest.main()
