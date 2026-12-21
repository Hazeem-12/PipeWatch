"""Rule-based simulation and isolation checks."""
import unittest
from contextlib import contextmanager
from datetime import datetime,timedelta,timezone
from unittest.mock import MagicMock
from uuid import uuid4
from fastapi import FastAPI,HTTPException
from fastapi.testclient import TestClient
from backend import v2_simulation as sim, v2


def topology(n):
    stations=[dict(id=uuid4(),name=f"Station {i+1}",station_code=f"S{i+1:02}",sequence_no=i+1) for i in range(n)]
    sections=[dict(id=uuid4(),section_no=i+1,upstream_station_id=stations[i]["id"],downstream_station_id=stations[i+1]["id"]) for i in range(n-1)]
    return stations,sections


class SimulationTests(unittest.TestCase):
    def test_normal_baseline_all_sizes_no_false_alarms(self):
        for count in (2,5,20):
            a,b=topology(count);state=sim.base_state();now=datetime.now(timezone.utc)
            for i in range(200):
                sim.sample(state,a,b,now+timedelta(seconds=2*i))
                self.assertTrue(all(s["status"]=="normal" for s in state["sections"]))
                self.assertTrue(all(r["pressure_bar"]>0 for r in state["readings"]))
            self.assertEqual(len(state["history"]),60)

    def test_each_fault_confirms_only_its_mapped_section(self):
        a,b=topology(20);now=datetime.now(timezone.utc)
        for fault in range(1,20):
            state=sim.base_state();state["fault"]=fault
            for i in range(1,4):
                sim.sample(state,a,b,now+timedelta(seconds=i*2))
                abnormal=[s for s in state["sections"] if s["status"]!="normal"]
                self.assertEqual(len(abnormal),1)
                self.assertEqual(abnormal[0]["section_no"],fault)
                self.assertEqual(abnormal[0]["id"],str(b[fault-1]["id"]))
                self.assertEqual(abnormal[0]["status"],"confirmed" if i==3 else "suspected")
                self.assertEqual(abnormal[0]["streak"],i)
            self.assertGreater(abnormal[0]["estimated_loss_m3"],0)
            state["fault"]=None
            sim.sample(state,a,b,now+timedelta(seconds=8),count_interval=False)
            self.assertTrue(all(x["status"]=="normal" for x in state["sections"]))

    def test_incident_created_only_for_confirmed_section(self):
        a,b=topology(5);state=sim.base_state();state["fault"]=2
        c=MagicMock();now=datetime.now(timezone.utc)
        for i in range(2):sim.sample(state,a,b,now+timedelta(seconds=2*i))
        sim.persist_incidents(c,uuid4(),uuid4(),state);c.execute.assert_not_called()
        sim.sample(state,a,b,now+timedelta(seconds=4))
        org,pid,incident=uuid4(),uuid4(),uuid4()
        c.execute.return_value.fetchone.return_value={"id":incident}
        sim.persist_incidents(c,org,pid,state)
        self.assertEqual(c.execute.call_args_list[0].args[1][:3],(org,pid,b[1]["id"]))
        self.assertIn("ON CONFLICT",c.execute.call_args_list[0].args[0])
        self.assertEqual(c.execute.call_args_list[1].args[1],(incident,org))
        self.assertIn("pipewatch.notifications",c.execute.call_args_list[1].args[0])
        # Continued readings update loss but do not re-send alerts.
        c.reset_mock();c.execute.return_value.fetchone.return_value=None
        sim.persist_incidents(c,org,pid,state)
        self.assertIn("UPDATE pipewatch.incidents",c.execute.call_args.args[0])
        self.assertEqual(c.execute.call_count,2)

    def test_no_background_catchup_and_run_limits(self):
        a,b=topology(2);state=sim.base_state();now=datetime.now(timezone.utc)
        state["running"]=True
        sim.sample(state,a,b,now)
        self.assertTrue(sim.is_running(state,now+timedelta(seconds=2)))
        self.assertFalse(sim.is_running(state,now+timedelta(seconds=31)))
        state["run_ticks"]=sim.MAX_RUN_TICKS
        self.assertFalse(sim.is_running(state,now))

    def test_membership_and_roles_before_access(self):
        c=MagicMock()
        @contextmanager
        def connection():yield c
        for role,expected in [(None,404),("viewer",403)]:
            def membership(conn,org,user,allowed=None):
                if role is None:raise HTTPException(404,"Not found")
                if allowed and role not in allowed:raise HTTPException(403,"Not allowed")
            app=FastAPI();app.include_router(sim.build_router(connection,lambda c,r:{"id":uuid4()},membership,lambda *a:None))
            client=TestClient(app)
            path=f"/api/v2/organizations/{uuid4()}/pipelines/{uuid4()}/simulation"
            for suffix in ("start","tick","pause","clear"):
                self.assertEqual(client.post(path+"/"+suffix).status_code,expected)
            self.assertEqual(client.post(path+"/leak",json={"section":1}).status_code,expected)
            if role is None:self.assertEqual(client.get(path).status_code,404)
        c.execute.assert_not_called()

    def test_monitoring_ui(self):
        r=TestClient(v2.app).get("/maps")
        self.assertEqual(r.status_code,200)
        self.assertIn("Leak detection simulation",r.text)
        self.assertIn("Inject simulated leak",r.text)


if __name__=="__main__":unittest.main()
