"""Checks public HTTPS deployment configuration in an isolated database."""
import os
import tempfile
import unittest
import sys
from pathlib import Path
from fastapi.testclient import TestClient

os.environ["PIPEWATCH_PUBLIC"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
import main

class PublicModeTests(unittest.TestCase):
    def test_https_protections(self):
        with tempfile.TemporaryDirectory() as d:
            main.DB = Path(d) / "test.sqlite3"
            main._auth_attempts.clear()
            with TestClient(main.app, base_url="https://pipewatch.example") as client:
                self.assertEqual(client.get("/api/health").status_code, 200)
                response = client.post("/api/register", json={
                    "organization":"Example Energy", "name":"Demo Operator",
                    "email":"demo@example.com", "password":"DemoPassword123!"
                }, headers={"origin":"https://pipewatch.example"})
                self.assertEqual(response.status_code, 201)
                cookie = response.headers["set-cookie"]
                for flag in ["__Host-pipewatch_session=", "Secure", "HttpOnly", "SameSite=strict"]:
                    self.assertIn(flag, cookie)
                self.assertEqual(client.get("/api/me").status_code, 200)
                self.assertEqual(client.post("/api/simulation/reset", json={}, headers={"origin":"https://other.example"}).status_code, 403)
                self.assertEqual(client.post("/api/simulation/reset", json={}, headers={"origin":"https://pipewatch.example"}).status_code, 200)
                self.assertEqual(client.post("/api/logout", json={}).status_code, 200)
                self.assertEqual(client.get("/api/me").status_code, 401)
                for _ in range(19):
                    client.post("/api/login", json={"email":"invalid@example.com", "password":"invalid"})
                self.assertEqual(client.post("/api/login", json={"email":"invalid@example.com", "password":"invalid"}).status_code, 429)

if __name__ == "__main__":
    unittest.main()
