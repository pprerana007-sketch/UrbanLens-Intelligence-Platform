"""Unit and API tests for the unsupervised ML intelligence layer."""
import atexit
import json
import os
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
from urbanlens import grid, ml  # noqa: E402

MG_ROAD = (12.9756, 77.6066)
KORAMANGALA = (12.9352, 77.6245)


class MLModels(unittest.TestCase):
    def test_lazy_auto_training_when_bundle_missing(self):
        with tempfile.TemporaryDirectory() as model_dir:
            bundle_path = Path(model_dir) / "ml_bundle.joblib"
            metrics_path = Path(model_dir) / "ml_metrics.json"
            self.assertFalse(bundle_path.exists())
            ml.clear_cache()
            try:
                with patch.object(ml, "BUNDLE_PATH", bundle_path), patch.object(
                    ml, "METRICS_PATH", metrics_path
                ):
                    summary = ml.get_ml_summary()
                self.assertTrue(bundle_path.exists())
                self.assertTrue(metrics_path.exists())
                self.assertEqual(summary["n_cells"], len(grid.cells()))
                saved = json.loads(metrics_path.read_text(encoding="utf-8"))
                self.assertEqual(saved["n_cells"], summary["n_cells"])
            finally:
                ml.clear_cache()

    def test_clusters_and_silhouette_score(self):
        summary = ml.get_ml_summary()
        self.assertEqual(summary["n_cells"], 714)
        self.assertGreater(summary["n_features"], 20)
        self.assertTrue(-1.0 <= summary["silhouette_score"] <= 1.0)
        self.assertGreater(summary["silhouette_score"], 0.25)

        n_clusters = summary["n_clusters"]
        self.assertIn(n_clusters, (3, 4, 5, 6))
        clusters = summary["clusters"]
        self.assertEqual(len(clusters), n_clusters)
        self.assertEqual([c["id"] for c in clusters], list(range(n_clusters)))
        labels = [c["label"] for c in clusters]
        self.assertEqual(len(set(labels)), n_clusters)
        self.assertEqual(sum(c["count"] for c in clusters), summary["n_cells"])
        for c in clusters:
            self.assertGreater(c["count"], 0)
            self.assertIn("centroid_averages", c)
            self.assertIn("residential_adjusted", c["centroid_averages"])

    def test_outlier_detection_rate_and_top_outliers(self):
        summary = ml.get_ml_summary()
        rate = summary["outlier_count"] / summary["n_cells"]
        self.assertAlmostEqual(rate, 0.05, delta=0.01)

        outliers = summary["top_outliers"]
        self.assertEqual(len(outliers), 10)
        scores = [o["anomaly_score"] for o in outliers]
        self.assertEqual(scores, sorted(scores, reverse=True))
        for o in outliers:
            self.assertIn("cell_id", o)
            self.assertIn("ward", o)
            self.assertGreater(o["anomaly_score"], 0.0)
            self.assertTrue(o["reason"])

        # Verify consistency with per-cell insights
        cells = grid.cells()
        flagged = sum(1 for c in cells if ml.get_cell_ml_insights(c["id"])["is_outlier"])
        self.assertEqual(flagged, summary["outlier_count"])

    def test_cell_similarity_excludes_self_and_is_sorted(self):
        summary = ml.get_ml_summary()
        cells = grid.cells()
        sample_id = cells[len(cells) // 2]["id"]
        insight = ml.get_cell_ml_insights(sample_id)
        self.assertIsNotNone(insight)
        self.assertIn(insight["cluster_id"], range(summary["n_clusters"]))
        self.assertIsInstance(insight["cluster_label"], str)
        self.assertIsInstance(insight["is_outlier"], bool)
        self.assertIsInstance(insight["anomaly_score"], float)

        sim = insight["similar_cells"]
        self.assertEqual(len(sim), 5)
        self.assertTrue(all(s["cell_id"] != sample_id for s in sim))
        self.assertTrue(all(s["ward"] for s in sim))
        sims = [s["similarity"] for s in sim]
        self.assertEqual(sims, sorted(sims, reverse=True))
        self.assertTrue(all(-1.0 <= v <= 1.0001 for v in sims))

        self.assertIsNone(ml.get_cell_ml_insights("nonexistent_cell"))

    def test_point_snap_to_nearest_cell(self):
        res = ml.get_point_ml_insights(*MG_ROAD)
        self.assertIn("cell_id", res)
        self.assertIn("distance_m", res)
        self.assertGreaterEqual(res["distance_m"], 0.0)
        self.assertLess(res["distance_m"], 1000.0)
        self.assertEqual(len(res["similar_cells"]), 5)


class MLApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        cls.client.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.client.__exit__(None, None, None)

    def test_ml_endpoints_and_docs_tag(self):
        summary = self.client.get("/api/ml/summary")
        self.assertEqual(summary.status_code, 200)
        sdata = summary.json()
        self.assertEqual(sdata["n_cells"], 714)
        self.assertEqual(len(sdata["clusters"]), sdata["n_clusters"])

        cell_id = sdata["top_outliers"][0]["cell_id"]
        cell_res = self.client.get(f"/api/ml/cell/{cell_id}")
        self.assertEqual(cell_res.status_code, 200)
        cdata = cell_res.json()
        self.assertEqual(cdata["cell_id"], cell_id)
        self.assertTrue(cdata["is_outlier"])
        self.assertEqual(cdata["reason"], sdata["top_outliers"][0]["reason"])
        self.assertEqual(len(cdata["similar_cells"]), 5)

        cells_res = self.client.get("/api/ml/cells")
        self.assertEqual(cells_res.status_code, 200)
        cells_data = cells_res.json()
        self.assertEqual(cells_data["n_cells"], 714)
        self.assertEqual(len(cells_data["cells"]), 714)
        self.assertEqual(sum(1 for c in cells_data["cells"] if c["is_outlier"]), sdata["outlier_count"])
        top_ids = {o["cell_id"] for o in sdata["top_outliers"]}
        other_outlier = next(c for c in cells_data["cells"] if c["is_outlier"] and c["cell_id"] not in top_ids)
        other_res = self.client.get(f"/api/ml/cell/{other_outlier['cell_id']}").json()
        self.assertTrue(other_res["reason"])

        missing_res = self.client.get("/api/ml/cell/not_a_real_cell")
        self.assertEqual(missing_res.status_code, 404)

        pt_res = self.client.get(f"/api/ml/point?lat={KORAMANGALA[0]}&lon={KORAMANGALA[1]}")
        self.assertEqual(pt_res.status_code, 200)
        pdata = pt_res.json()
        self.assertIn("distance_m", pdata)
        self.assertLess(pdata["distance_m"], 1000.0)
        self.assertIn("cluster_label", pdata)

        oob_res = self.client.get("/api/ml/point?lat=20.0&lon=77.6")
        self.assertEqual(oob_res.status_code, 422)

        openapi = self.client.get("/openapi.json").json()
        for path in ("/api/ml/summary", "/api/ml/cells", "/api/ml/cell/{cell_id}", "/api/ml/point"):
            self.assertIn("ML Intelligence", openapi["paths"][path]["get"]["tags"])


if __name__ == "__main__":
    unittest.main()
