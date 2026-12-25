import tempfile
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from docdrift.api.main import create_app
from docdrift.core import analyze, Snapshot, Pull
from docdrift.core.github import parse_files
import asyncio

origin = "http://127.0.0.1:8765"
headers = {"origin": origin, "x-docdrift": "1"}
url = "https://github.com/owner/repo/pull/42"


class API(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.app = create_app({"DOCDRIFT_DATA": tmp.name}, workers=0)
        self.client = TestClient(self.app, base_url=origin, headers=headers)
        self.other = TestClient(self.app, base_url=origin, headers=headers)
        self.store = self.app.state.store

    def submit(self):
        res = self.client.post("/api/checks", json={"url": url})
        self.assertEqual(res.status_code, 202, res.text)
        return res.json()["id"]

    def complete(self):
        cid = self.submit()
        change = dict(
            filename="app.py",
            patch="@@ -1 +1 @@\n-Port=3000\n+Port=4000",
            additions=1,
            deletions=1,
        )
        snapshot = Snapshot(
            Pull.parse(url),
            "a" * 40,
            "b" * 40,
            "README.md",
            ("# Tool", "Port: 3000"),
            *parse_files([change], 1, "README.md"),
        )
        self.store.finish(cid, asyncio.run(analyze(snapshot, None)))
        return self.client.get("/api/checks/" + cid).json()

    def test_invalid(self):
        for body in [{"url": "https://evil.example"}, {"url": url, "model": "a"}]:
            self.assertIn(
                self.client.post("/api/checks", json=body).status_code, (400, 422)
            )

    def test_origin(self):
        self.assertEqual(
            self.client.post(
                "/api/checks",
                json={"url": url},
                headers={"origin": "https://evil.example"},
            ).status_code,
            403,
        )

    def test_limits(self):
        self.assertEqual(
            self.client.post("/api/checks", json={"url": "x" * 5000}).status_code, 413
        )
        for i in range(5):
            self.submit()
        res = self.client.post("/api/checks", json={"url": url})
        self.assertEqual(res.status_code, 429)
        self.assertIn("retry-after", res.headers)

    def test_report(self):
        r = self.complete()
        self.assertEqual(r["sync_score"], 50)
        self.assertEqual(r["findings"][0]["pair_text"], "Port=3000")
        self.assertEqual(r["breakdown"][0]["finding_count"], 1)
        self.assertNotIn("session_id", r)
        self.assertEqual(self.other.get("/api/checks/" + r["id"]).status_code, 404)
        self.assertEqual(self.other.get("/api/checks").json()["items"], [])

    def test_history(self):
        r = self.complete()
        self.assertEqual(
            self.client.get("/api/checks?q=repo%2342").json()["items"][0]["id"], r["id"]
        )
        self.assertEqual(self.client.get("/api/checks?q=missing").json()["items"], [])
        self.assertEqual(
            self.client.get("/api/repositories/owner/repo/trend").json()[0][
                "sync_score"
            ],
            50,
        )

    def test_review(self):
        r = self.complete()
        path = "/api/findings/" + r["findings"][0]["id"]
        body = {"status": "fixed", "revision": 0}
        self.assertEqual(self.other.patch(path, json=body).status_code, 404)
        changed = self.client.patch(path, json=body).json()
        self.assertEqual(changed["reviewed_count"], 1)
        self.assertEqual(changed["sync_score"], 50)
        self.assertEqual(self.client.patch(path, json=body).status_code, 409)
        self.assertEqual(
            self.client.post(path + "/undo", json={"revision": 1}).json()[
                "reviewed_count"
            ],
            0,
        )

    def test_connections(self):
        path = "/api/connections"
        data = dict(provider="gemini", model="sample", key="temporary-test-secret")
        with patch("docdrift.api.main.test_connection", return_value={}):
            receipt = self.client.post(path + "/test", json=data).json()["receipt"]
        res = self.client.post(path, json=data | dict(receipt=receipt))
        self.assertEqual(res.status_code, 201, res.text)
        cid = res.json()["id"]
        self.assertEqual(
            self.client.post(path, json=data | dict(receipt=receipt)).status_code, 409
        )
        self.assertNotIn(data["key"], self.client.get(path).text)
        self.assertNotIn(
            data["key"].encode(),
            self.store.one("SELECT ciphertext FROM provider_connections")["ciphertext"],
        )
        self.assertEqual(self.other.delete(path + "/" + cid).status_code, 404)
        self.assertEqual(
            self.client.post(
                "/api/checks", json=dict(url=url, connection_id=cid)
            ).status_code,
            202,
        )
        self.assertEqual(self.client.delete(path + "/" + cid).status_code, 200)
        self.assertEqual(
            self.client.post(
                "/api/checks", json=dict(url=url, connection_id=cid)
            ).status_code,
            404,
        )
