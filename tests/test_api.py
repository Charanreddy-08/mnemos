import tempfile
import unittest
from pathlib import Path
from fastapi.testclient import TestClient
from mnemos.main import create_app

class APITest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.client = TestClient(create_app(Path(self.temp.name)/"test.sqlite"))
    def tearDown(self):
        self.client.close()
        self.temp.cleanup()
    def capture(self,title="Architecture",body="Use PostgreSQL for reliable storage",tags=None):
        r=self.client.post("/api/memories",json={"title":title,"body":body,"kind":"decision","tags":tags or ["database"]})
        self.assertEqual(r.status_code,201)
        return r.json()
    def test_temporal_revision_and_archive(self):
        old=self.capture()
        new=self.client.put("/api/memories/"+old["root_id"],json={"title":"Changed database","body":"Use SQLite","kind":"decision"}).json()
        self.assertEqual(new["parent_id"],old["id"])
        self.assertEqual(self.client.get("/api/memories",params={"as_of":old["recorded_at"]}).json()[0]["id"],old["id"])
        self.assertEqual(self.client.get("/api/memories").json()[0]["id"],new["id"])
        self.client.delete("/api/memories/"+old["root_id"])
        self.assertEqual(self.client.get("/api/memories").json(),[])
        self.assertEqual(len(self.client.get("/api/memories/"+old["root_id"]+"/history").json()),3)
    def test_search_and_graph(self):
        a=self.capture()
        b=self.capture("Another note","Review database migrations")
        self.assertEqual(self.client.get("/api/search",params={"q":"PostgreSQL"}).json()[0]["root_id"],a["root_id"])
        self.assertEqual(self.client.post("/api/links",json={"source_id":a["root_id"],"target_id":b["root_id"],"relation":"SUPPORTS"}).status_code,201)
        graph=self.client.get("/api/graph").json()
        self.assertEqual(len(graph["nodes"]),3)
        self.assertEqual(len(graph["edges"]),3)
        self.assertEqual(self.client.get("/api/ask",params={"q":"PostgreSQL"}).json()["sources"][0]["root_id"],a["root_id"])
    def test_validation_and_ui(self):
        self.assertEqual(self.client.get("/").status_code,200)
        self.assertEqual(self.client.post("/api/memories",json={"title":"","body":"test"}).status_code,422)
        self.assertEqual(self.client.get("/api/memories",params={"as_of":"bad"}).status_code,422)
        self.assertEqual(self.client.get("/api/health").json()["status"],"ok")

if __name__=="__main__":
    unittest.main()
