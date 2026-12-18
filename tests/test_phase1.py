"""Phase 1 unit and integration tests:
- Unified Valhalla road-network routing, polyline6 decoding, SQLite cache, and explicit offline fallback
- Multi-year population provenance and growth-rate math (including GeoTIFF ingestion)
- Grid Intelligence & ML API schema alignment
"""
import atexit
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch

tmp = tempfile.TemporaryDirectory()
atexit.register(tmp.cleanup)
os.environ.setdefault("URBANLENS_DATA", tmp.name)
os.environ.pop("DATABASE_URL", None)

import httpx  # noqa: E402
import numpy as np  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image, TiffImagePlugin  # noqa: E402
from sqlalchemy import select  # noqa: E402

from app import app  # noqa: E402
from scripts import build_population_layer  # noqa: E402
from urbanlens import db, population, routing  # noqa: E402

MG_ROAD = (12.9756, 77.6066)
KORAMANGALA = (12.9352, 77.6245)


def _mock_valhalla_route_response(coords, length_km=2.34, time_sec=840.0):
    encoded = routing.encode_polyline6(coords)
    mock_resp = MagicMock()
    mock_resp.raise_for_status.return_value = None
    mock_resp.json.return_value = {
        "trip": {
            "units": "kilometers",
            "summary": {"length": length_km, "time": time_sec},
            "legs": [{"shape": encoded, "summary": {"length": length_km, "time": time_sec}}],
        }
    }
    return mock_resp


def _mock_valhalla_isochrone_response(lat, lon, delta=0.005):
    ring = [
        [lon - delta, lat - delta],
        [lon + delta, lat - delta],
        [lon + delta, lat + delta],
        [lon - delta, lat + delta],
        [lon - delta, lat - delta],
    ]
    mock_resp = MagicMock()
    mock_resp.raise_for_status.return_value = None
    mock_resp.json.return_value = {
        "features": [{"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [ring]}}]
    }
    return mock_resp


class RoutingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        cls.client.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.client.__exit__(None, None, None)

    def test_polyline6_roundtrip_and_parsing(self):
        pts = [[12.975601, 77.606602], [12.976210, 77.607950], [12.977100, 77.609400]]
        enc = routing.encode_polyline6(pts)
        dec = routing.decode_polyline6(enc)
        self.assertEqual(len(dec), len(pts))
        for (a_lat, a_lon), (b_lat, b_lon) in zip(pts, dec):
            self.assertAlmostEqual(a_lat, b_lat, places=6)
            self.assertAlmostEqual(a_lon, b_lon, places=6)

    def test_route_network_parsing_sqlite_cache_and_offline_resilience(self):
        pts = [[12.9756, 77.6066], [12.9720, 77.6120], [12.9680, 77.6180]]
        with patch("urbanlens.routing.httpx.get", return_value=_mock_valhalla_route_response(pts, 1.85, 1320.0)) as mock_get:
            res1 = routing.route(12.9756, 77.6066, 12.9680, 77.6180, mode="walk")
        mock_get.assert_called_once()
        self.assertEqual(res1["routing_source"], "valhalla_road_network")
        self.assertEqual(res1["method"], "valhalla_road_network")
        self.assertFalse(res1["is_fallback"])
        self.assertFalse(res1["confidence_reduced"])
        self.assertFalse(res1["cached"])
        self.assertEqual(res1["road_distance_m"], 1850.0)
        self.assertEqual(res1["travel_time_min"], 22.0)
        self.assertEqual(len(res1["coordinates"]), 3)

        # Verify entry was persisted in SQLite route_cache
        ck = routing._route_cache_key(12.9756, 77.6066, 12.9680, 77.6180, "walk")
        with db.engine.connect() as conn:
            row = conn.execute(select(db.route_cache).where(db.route_cache.c.cache_key == ck)).mappings().first()
        self.assertIsNotNone(row)
        self.assertEqual(row["routing_source"], "valhalla_road_network")

        # Repeated request when Valhalla is offline MUST serve from SQLite cache
        with patch("urbanlens.routing.httpx.get", side_effect=httpx.ConnectError("offline")) as mock_offline:
            res2 = routing.route(12.9756, 77.6066, 12.9680, 77.6180, mode="walk")
        mock_offline.assert_not_called()
        self.assertTrue(res2["cached"])
        self.assertEqual(res2["routing_source"], "valhalla_road_network")
        self.assertEqual(res2["road_distance_m"], 1850.0)
        self.assertEqual(res2["travel_time_min"], 22.0)

    def test_explicit_offline_fallback_never_fakes_travel_time(self):
        # Distinct uncached coordinates for bicycle mode
        with patch("urbanlens.routing.httpx.get", side_effect=httpx.ReadTimeout("timeout")):
            fb = routing.route(12.9111, 77.5911, 12.9222, 77.6022, mode="bicycle")
        self.assertEqual(fb["routing_source"], "straight_line_fallback")
        self.assertEqual(fb["method"], "straight_line_approximation")
        self.assertTrue(fb["is_fallback"])
        self.assertTrue(fb["confidence_reduced"])
        self.assertIsNone(fb["road_distance_m"])
        self.assertIsNone(fb["travel_time_min"])
        self.assertGreater(fb["straight_line_distance_m"], 1000)
        self.assertEqual(len(fb["coordinates"]), 2)

        # Fallback failure must NOT be stored in route_cache
        ck = routing._route_cache_key(12.9111, 77.5911, 12.9222, 77.6022, "bicycle")
        self.assertIsNone(routing._cache_get(ck))

    def test_osrm_fallback_when_valhalla_fails_or_rate_limits(self):
        pts = [[12.9597, 77.5889], [12.9610, 77.5902], [12.9625, 77.5918]]
        osrm_resp = MagicMock()
        osrm_resp.raise_for_status.return_value = None
        osrm_resp.json.return_value = {
            "code": "Ok",
            "routes": [
                {
                    "geometry": routing.encode_polyline6(pts),
                    "distance": 480.0,
                    "duration": 360.0,
                }
            ],
        }

        def _valhalla_fails_osrm_ok(url, **kwargs):
            if "router.project-osrm.org" in url:
                return osrm_resp
            raise httpx.ReadTimeout("valhalla timeout")

        with patch("urbanlens.routing.httpx.get", side_effect=_valhalla_fails_osrm_ok):
            res = routing.route(12.9597, 77.5889, 12.9625, 77.5918, mode="walk")
        self.assertEqual(res["routing_source"], "osrm_road_network")
        self.assertEqual(res["method"], "osrm_road_network")
        self.assertEqual(res["label"], "Road Network (OSM)")
        self.assertFalse(res["is_fallback"])
        self.assertFalse(res["confidence_reduced"])
        self.assertEqual(res["road_distance_m"], 480.0)
        self.assertEqual(res["travel_time_min"], 6.0)
        self.assertEqual(len(res["coordinates"]), 3)

        # Verify cached as osrm_road_network in SQLite
        with patch("urbanlens.routing.httpx.get", side_effect=httpx.ConnectError("offline")) as mock_off:
            cached_res = routing.route(12.9597, 77.5889, 12.9625, 77.5918, mode="walk")
        mock_off.assert_not_called()
        self.assertTrue(cached_res["cached"])
        self.assertEqual(cached_res["routing_source"], "osrm_road_network")
        self.assertEqual(cached_res["label"], "Road Network (OSM)")

    def test_isochrones_for_walk_drive_and_bicycle(self):
        with patch("urbanlens.routing.httpx.get", return_value=_mock_valhalla_isochrone_response(12.9711, 77.5911)):
            iso = routing.isochrones(12.9711, 77.5911, mode="bicycle", minutes_list=(5, 10, 15, 20, 30))
        self.assertEqual(iso["routing_source"], "valhalla_road_network")
        self.assertEqual(len(iso["isochrones"]), 5)
        self.assertEqual([b["minutes"] for b in iso["isochrones"]], [5, 10, 15, 20, 30])

        with patch("urbanlens.routing.httpx.get", side_effect=httpx.ConnectError("offline")):
            iso_fb = routing.isochrones(12.9611, 77.5811, mode="drive", minutes_list=(5, 10))
        self.assertEqual(iso_fb["routing_source"], "straight_line_fallback")
        self.assertEqual(iso_fb["method"], "straight_line_approximation")
        self.assertTrue(iso_fb["confidence_reduced"])

    def test_routing_api_endpoints_and_nearest_access(self):
        pts = [[12.9756, 77.6066], [12.9780, 77.6090]]
        with patch("urbanlens.routing.httpx.get", return_value=_mock_valhalla_route_response(pts, 0.95, 420.0)):
            r = self.client.get("/api/routing/route?from_lat=12.9756&from_lon=77.6066&to_lat=12.9780&to_lon=77.6090&mode=drive")
        self.assertEqual(r.status_code, 200)
        data = r.json()
        self.assertEqual(data["mode"], "drive")
        self.assertEqual(data["routing_source"], "valhalla_road_network")
        self.assertEqual(data["road_distance_m"], 950.0)
        self.assertEqual(data["travel_time_min"], 7.0)

        # Nearest access default 6 categories (hospital, metro, bus_stop, school, pharmacy, fire_station) under offline fallback
        with patch("urbanlens.routing.httpx.get", side_effect=httpx.ConnectError("offline")):
            na = self.client.get(f"/api/routing/nearest-access?lat={KORAMANGALA[0]}&lon={KORAMANGALA[1]}&mode=walk")
        self.assertEqual(na.status_code, 200)
        na_data = na.json()
        self.assertEqual([f["key"] for f in na_data["facilities"]], ["hospital", "metro", "bus_stop", "school", "pharmacy", "fire_station"])
        self.assertEqual(na_data["routing_source"], "straight_line_fallback")
        self.assertTrue(na_data["confidence_reduced"])
        self.assertTrue(all(f["travel_time_min"] is None for f in na_data["facilities"] if f["found"]))

        # Custom subset for Grid cell (metro, hospital, park) with mocked Valhalla
        with patch("urbanlens.routing.httpx.get", return_value=_mock_valhalla_route_response(pts, 1.2, 600.0)):
            sub = self.client.get(f"/api/routing/nearest-access?lat={MG_ROAD[0]}&lon={MG_ROAD[1]}&mode=walk&categories=metro,hospital,park")
        self.assertEqual(sub.status_code, 200)
        sub_data = sub.json()
        self.assertEqual([f["key"] for f in sub_data["facilities"]], ["metro", "hospital", "park"])
        self.assertEqual(sub_data["routing_source"], "valhalla_road_network")
        self.assertEqual(sub_data["facilities"][0]["travel_time_min"], 10.0)

        # Bounds / invalid mode validation
        self.assertEqual(self.client.get("/api/routing/route?from_lat=20&from_lon=77.6&to_lat=12.97&to_lon=77.6&mode=walk").status_code, 422)
        self.assertEqual(self.client.get("/api/routing/route?from_lat=12.97&from_lon=77.6&to_lat=12.98&to_lon=77.6&mode=jetpack").status_code, 422)


class PopulationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        cls.client.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.client.__exit__(None, None, None)

    def test_growth_rate_math_and_edge_cases(self):
        # 3% annual growth over 10 years: 100,000 * 1.03^10 = 134,391.6379
        g = population.compute_growth_rate(100_000, 2011, 134_391.6379, 2021)
        self.assertIsNotNone(g)
        self.assertEqual(g["years"], 10)
        self.assertEqual(g["absolute_change"], 34392)
        self.assertAlmostEqual(g["percent_change"], 34.39, places=2)
        self.assertAlmostEqual(g["cagr_pct"], 3.0, places=2)

        self.assertIsNone(population.compute_growth_rate(100_000, 2021, 120_000, 2021))
        self.assertIsNone(population.compute_growth_rate(0, 2011, 100_000, 2021))
        self.assertIsNone(population.compute_growth_rate(None, 2011, 100_000, 2021))

    def test_baseline_provenance_in_api_and_trends(self):
        tr = self.client.get("/api/trends").json()
        pop = tr["population"]
        self.assertEqual(pop["epochs_available"], 2)
        self.assertEqual([e["dataset_key"] for e in pop["epochs"]], ["census2011", "ghs_pop_2025"])
        self.assertEqual(pop["latest"]["year"], 2025)
        self.assertEqual(pop["latest"]["epoch"], 2025)
        self.assertEqual(pop["latest"]["published"], "2023-05-01")
        self.assertEqual(pop["latest"]["data_type"], "gridded_estimate")
        self.assertEqual(pop["latest"]["provenance_label"], "Copernicus GHS-POP 2025 (100 m, Gridded Estimate — R2023A)")
        self.assertTrue(pop["growth_available"])
        self.assertIsNotNone(pop["growth"])

        res = self.client.get(f"/api/residential/assess?lat={MG_ROAD[0]}&lon={MG_ROAD[1]}").json()
        prov = res["population_provenance"]
        self.assertTrue(prov["available"])
        self.assertEqual(prov["year"], 2025)
        self.assertEqual(prov["epoch"], 2025)
        self.assertEqual(prov["dataset_key"], "ghs_pop_2025")
        self.assertEqual(prov["published"], "2023-05-01")
        self.assertEqual(prov["data_type"], "gridded_estimate")
        self.assertTrue(prov["is_estimated"])
        self.assertEqual(prov["provenance_label"], "Copernicus GHS-POP 2025 (100 m, Gridded Estimate — R2023A)")
        self.assertEqual(prov["baseline_label"], "Census 2011 (Historical Official Baseline)")

        # Verify provenance switching cleanly back to 2011-only baseline when extra epochs are absent
        c11_only = population.summarize_epochs_from_rows([
            {
                "year": 2011, "dataset_key": "census2011", "data_type": "official_census",
                "source": "Census 2011", "licence": "CC BY-SA 3.0", "published": "2011-03-01",
                "total_population": 8_443_675, "ward_count": 198,
            }
        ])
        self.assertEqual(c11_only["epochs_available"], 1)
        self.assertEqual(c11_only["latest"]["provenance_label"], "Census 2011 (Historical Official Baseline)")
        self.assertFalse(c11_only["growth_available"])

        # Outside coverage must clearly label unavailable rather than zero
        out_prov = population.point_population_provenance(None, None, {1000: {"coverage": 0.0}}, extra_epochs=[])
        self.assertFalse(out_prov["available"])
        self.assertIn("Unavailable", out_prov["observed_vs_estimated"])

    def test_geotiff_ingestion_and_multi_epoch_growth(self):
        # Create a real temporary GeoTIFF over central Bengaluru (2x2 float32 pixels)
        with tempfile.TemporaryDirectory() as tdir:
            tif_path = Path(tdir) / "test_worldpop.tif"
            arr = np.array([[250.0, 300.0], [150.0, 400.0]], dtype=np.float32)
            ifd = TiffImagePlugin.ImageFileDirectory_v2()
            ifd[33550] = (0.002, 0.002, 0.0)
            ifd[33922] = (0.0, 0.0, 0.0, 77.59, 12.98, 0.0)
            Image.fromarray(arr, mode="F").save(tif_path, format="TIFF", tiffinfo=ifd)

            epoch = build_population_layer.ingest_geotiff(
                tif_path,
                year=2020,
                source="WorldPop Test Fixture",
                licence="CC BY 4.0",
                published="2021-01-01",
            )
        self.assertEqual(epoch["year"], 2020)
        self.assertEqual(epoch["data_type"], "gridded_estimate")
        self.assertEqual(epoch["licence"], "CC BY 4.0")
        self.assertGreater(len(epoch["wards"]), 0)
        self.assertEqual(sum(w["population"] for w in epoch["wards"]), 1100)

        summary = population.summarize_epochs_from_rows([
            {
                "year": 2011, "dataset_key": "census2011", "data_type": "official_census",
                "source": "Census 2011", "licence": "CC BY-SA 3.0", "published": "2011-03-01",
                "total_population": 8_443_675, "ward_count": 198,
            },
            {
                "year": 2020, "dataset_key": epoch["dataset_key"], "data_type": epoch["data_type"],
                "source": epoch["source"], "licence": epoch["licence"], "published": epoch["published"],
                "total_population": 10_000_000, "ward_count": len(epoch["wards"]),
            },
        ])
        self.assertEqual(summary["epochs_available"], 2)
        self.assertEqual(summary["status"], "change between two observations")
        self.assertTrue(summary["growth_available"])
        self.assertEqual(summary["growth"]["years"], 9)
        self.assertEqual(summary["growth"]["from_data_type"], "official_census")
        self.assertEqual(summary["growth"]["to_data_type"], "gridded_estimate")


class GridMLSchemaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        cls.client.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.client.__exit__(None, None, None)

    def test_grid_and_ml_schema_alignment(self):
        lay = self.client.get("/api/grid-intelligence/layer?name=residential").json()
        ml_cells = self.client.get("/api/ml/cells").json()

        self.assertEqual(len(lay["cells"]), ml_cells["n_cells"])
        grid_ids = {c["id"] for c in lay["cells"]}
        ml_ids = {c["cell_id"] for c in ml_cells["cells"]}
        self.assertEqual(grid_ids, ml_ids)

        for c in lay["cells"][:15]:
            self.assertIn("ward", c)
            self.assertIn("coverage", c)
            self.assertTrue(c["ward"])
            self.assertTrue(0.0 <= c["coverage"] <= 1.0)

        sample_id = lay["cells"][10]["id"]
        cell_det = self.client.get(f"/api/grid-intelligence/cell/{sample_id}").json()
        ml_det = self.client.get(f"/api/ml/cell/{sample_id}").json()

        self.assertEqual(cell_det["cell"]["id"], ml_det["cell_id"])
        self.assertEqual(cell_det["cell"]["ward"], ml_det["ward"])
        self.assertAlmostEqual(cell_det["cell"]["lat"], ml_det["lat"], places=5)
        self.assertAlmostEqual(cell_det["cell"]["lon"], ml_det["lon"], places=5)

        # Separated Confidence & Observation Counts + Plain-English Explanation
        self.assertIn("confidence", cell_det)
        self.assertIn("score", cell_det["confidence"])
        self.assertIn("observations", cell_det)
        for key in ("pois_500m", "facilities_1500m", "flood_records", "census_coverage_pct", "available_indicators", "total_indicators"):
            self.assertIn(key, cell_det["observations"])
        self.assertIn("summary", cell_det["residential_explanation"])
        self.assertIn("positives", cell_det["residential_explanation"])
        self.assertIn("negatives", cell_det["residential_explanation"])


if __name__ == "__main__":
    unittest.main()
