import os, tempfile, time, unittest
from pathlib import Path
from fastapi.testclient import TestClient
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"backend"))
import main
class PipelineTests(unittest.TestCase):
    def test_demo_workflow(self):
        with tempfile.TemporaryDirectory() as root:
            main.DB=Path(root)/"test.sqlite3"
            with TestClient(main.app) as c:
                self.assertEqual(c.get("/api/simulation").status_code,401)
                data={"organization":"Delta Energy","name":"Demo Operator","email":"demo@example.com","password":"DemoPass123!"}
                self.assertEqual(c.post("/api/register",json=data).status_code,201)
                self.assertEqual(c.get("/api/me").json()["organization"],data["organization"])
                self.assertEqual(c.post("/api/register",json=data).status_code,409)
                normal=c.get("/api/simulation").json()
                self.assertEqual(len(normal["readings"]),5)
                self.assertTrue(all(s["status"]=="normal" for s in normal["sections"]))
                self.assertEqual(c.post("/api/simulation/leak",json={"section":3}).status_code,200)
                # Advance three samples deterministically through the same production engine.
                org=c.get("/api/me").json()["org_id"]
                with main.connection() as con:
                    state=main.load_state(con,org)
                    for j in range(3):
                        main.sample(state,con,org)
                        self.assertEqual(state["streak"],j+1)
                    main.save_state(con,org,state)
                after=c.get("/api/simulation").json()
                self.assertEqual(after["sections"][2]["status"],"confirmed")
                self.assertGreater(after["lost_m3"],0)
                with main.connection() as con:
                    state=main.load_state(con,org)
                    main.sample(state,con,org)
                    main.save_state(con,org,state)
                events=c.get("/api/incidents").json()
                self.assertEqual(len(events),1)
                event=events[0]["id"]
                self.assertEqual(c.post(f"/api/incidents/{event}/resolve",json={}).status_code,409)
                self.assertEqual(c.post("/api/simulation/leak",json={"section":None}).status_code,200)
                self.assertEqual(c.post(f"/api/incidents/{event}/resolve",json={}).status_code,200)
                self.assertTrue(c.get("/api/incidents").json()[0]["resolved_at"])
                self.assertEqual(c.post("/api/simulation/reset",json={}).status_code,200)
                self.assertEqual(c.get("/api/simulation").json()["fault"],None)
                self.assertEqual(c.post("/api/logout",json={}).status_code,200)
                self.assertEqual(c.get("/api/me").status_code,401)
                self.assertEqual(c.post("/api/login",json={"email":data["email"],"password":"wrong"}).status_code,401)
                self.assertEqual(c.post("/api/login",json={"email":data["email"],"password":data["password"]}).status_code,200)
                self.assertEqual(len(c.get("/api/incidents").json()),1)
                # A separate organization cannot view or resolve this record.
                self.assertEqual(c.post("/api/register",json={**data,"organization":"Second Org","email":"second@example.com"}).status_code,201)
                self.assertEqual(c.get("/api/incidents").json(),[])
                self.assertEqual(c.post(f"/api/incidents/{event}/resolve",json={}).status_code,404)
if __name__=="__main__": unittest.main()
