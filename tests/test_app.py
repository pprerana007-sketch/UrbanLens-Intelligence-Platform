import os
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
import httpx

import atexit
tmp = tempfile.TemporaryDirectory()
# Other test modules share this database engine, so clean up at interpreter exit.
atexit.register(tmp.cleanup)
os.environ["URBANLENS_DATA"] = tmp.name
os.environ.pop("DATABASE_URL", None)
from app import app

class AppTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        cls.client.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.client.__exit__(None,None,None)

    def test_frontend_and_catalog(self):
        page = self.client.get("/")
        self.assertEqual(page.status_code,200)
        self.assertIn("UrbanLens",page.text)
        import re
        asset = re.search(r'src="(/assets/[^"]+)"', page.text).group(1)
        self.assertEqual(self.client.get(asset).status_code,200)
        areas = self.client.get("/api/areas").json()
        self.assertGreaterEqual(len(areas),2495)
        self.assertEqual(sum(a["id"].startswith("ward-") for a in areas),369)
        self.assertEqual(self.client.get("/api/areas?q=brookfield").json()[0]["id"],"brookefield")
        self.assertEqual(self.client.get("/api/areas/missing").status_code,404)

    def test_public_records_comparison_and_exports(self):
        whitefield = self.client.get("/api/areas/whitefield").json()
        self.assertTrue(all(p.get("osm_id") for p in whitefield["points"]))
        self.assertTrue(any(p.get("address") for p in whitefield["points"]))
        self.assertEqual(whitefield["civic"]["ward"]["name"],"Whitefield")
        self.assertTrue(whitefield["civic"]["flood"])
        self.assertTrue(whitefield["civic"]["water"])
        self.assertEqual(len(whitefield["civic"]["air"]),3)
        self.assertEqual(whitefield["counts"]["Healthcare"],sum(p["category"]=="Healthcare" for p in whitefield["points"]))
        results = self.client.get("/api/compare?ids=whitefield,jayanagar,hsr-layout").json()
        self.assertEqual(len(results),3)
        self.assertNotEqual(results[0]["counts"],results[1]["counts"])
        self.assertEqual(self.client.get("/api/compare?ids=whitefield,whitefield").status_code,422)
        self.assertEqual(self.client.get("/api/insights").json()["total"],369)
        csv = self.client.get("/api/areas/whitefield/facilities.csv")
        self.assertIn("Published address",csv.text)
        self.assertIn("https://www.openstreetmap.org",csv.text)
        pdf = self.client.get("/api/areas/whitefield/report.pdf")
        self.assertEqual(pdf.headers["content-type"],"application/pdf")
        self.assertTrue(pdf.content.startswith(b"%PDF"))

    def test_osm_snapshot_and_failure(self):
        empty = self.client.get("/api/areas/jayanagar?mode=osm").json()
        self.assertGreater(empty["counts"]["Healthcare"],0)
        with patch("urbanlens.analysis.osm",side_effect=httpx.ReadTimeout("test")):
            self.assertEqual(self.client.post("/api/areas/jayanagar/refresh").status_code,503)
        points = [{"category":"Healthcare","name":"Fixture clinic","lat":12.930,"lon":77.582,"osm_id":"node/1"},
                  {"category":"Education","name":"Outside fixture","lat":13.0,"lon":77.58,"osm_id":"node/2"}]
        with patch("urbanlens.analysis.osm",return_value=(points,14.7,"2026-10-01T08:00:00Z")) as mock:
            res = self.client.post("/api/areas/jayanagar/refresh").json()
            self.assertEqual(res["counts"]["Healthcare"],1)
            self.assertEqual(res["counts"]["Education"],0)
            self.assertEqual(res["risks"],{})
            self.assertEqual(self.client.post("/api/areas/jayanagar/refresh").status_code,200)
            mock.assert_called_once()

    def test_z_account_custom_area_and_report(self):
        r = self.client.post("/api/areas",json={"name":"Test Layout","lat":12.94,"lon":77.61})
        self.assertEqual(r.status_code,201)
        path = "/api/areas/test-layout/issues"
        issue = {"category":"Waterlogging","description":"Fixture waterlogging report","lat":12.9401,"lon":77.6101}
        self.assertEqual(self.client.post(path,json=issue).status_code,401)
        self.assertEqual(self.client.post("/api/account/signup",json={"email":"test@example.com","password":"local-example-123"}).status_code,200)
        self.assertEqual(self.client.post(path,json=dict(issue,lat=13.05)).status_code,422)
        self.assertEqual(self.client.post(path,json=issue).status_code,201)
        self.assertEqual(self.client.get("/api/areas/test-layout").json()["issues"][0]["source"],"User report · unverified")
        self.assertEqual(self.client.post("/api/logout").status_code,200)
        self.assertIsNone(self.client.get("/api/account").json()["email"])
        self.assertEqual(self.client.post("/api/account/login",json={"email":"test@example.com","password":"local-example-123"}).status_code,200)

if __name__ == "__main__":
    unittest.main()
