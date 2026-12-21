"""Validation, privacy and role tests for v2 geography endpoints."""
import unittest
from contextlib import contextmanager
from unittest.mock import MagicMock
from uuid import uuid4

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError

from backend import v2, v2_maps as maps


def payload(**overrides):
    data=dict(name="Training route",description="Fictional route",
              coordinates=[[3.8,7.3],[3.9,7.4],[4.0,7.5]],
              stations=[{"vertex_index":0,"name":"First"},{"vertex_index":2,"name":"Last"}])
    data.update(overrides)
    return data


class MappingTests(unittest.TestCase):
    def test_route_requires_endpoints_and_unique_points(self):
        self.assertEqual(len(maps.PipelineInput(**payload()).coordinates),3)
        bad=[
            {"coordinates":[[3.9,7.4],[3.9,7.4]]},
            {"coordinates":[[181,7],[3,5]]},
            {"coordinates":[[0,89],[3,5]]},
            {"coordinates":[[float("inf"),0],[3,5]]},
            {"coordinates":[[179,7],[-179,7]]},
            {"stations":[{"vertex_index":0,"name":"A"},{"vertex_index":1,"name":"B"}]},
            {"stations":[{"vertex_index":0,"name":"A"},{"vertex_index":0,"name":"B"}]},
            {"stations":[{"vertex_index":0,"name":" "},{"vertex_index":2,"name":"B"}]},
        ]
        for case in bad:
            with self.subTest(case=case),self.assertRaises(ValidationError):
                maps.PipelineInput(**payload(**case))

    def test_station_creation_links_adjacent_stations(self):
        conn=MagicMock(); a,b=uuid4(),uuid4(); org,pipeline=uuid4(),uuid4()
        conn.execute.return_value.fetchone.side_effect=[{"id":a},{"id":b}]
        maps.insert_stations(conn,org,pipeline,maps.PipelineInput(**payload()))
        self.assertEqual(conn.execute.call_count,3)
        self.assertEqual(conn.execute.call_args.args[1],(org,pipeline,a,b,1))
        self.assertEqual(conn.execute.call_args_list[0].args[1][-2:],(3.8,7.3))

    def test_cross_tenant_and_role_check_precede_data_access(self):
        org,pipeline=uuid4(),uuid4()
        conn=MagicMock()
        @contextmanager
        def connection():yield conn
        user={"id":uuid4()}
        for role,expected in [(None,404),("viewer",403)]:
            def membership(c,org_id,uid,allowed=None):
                if role is None:raise HTTPException(404,"Organization not found.")
                if allowed and role not in allowed:raise HTTPException(403,"No permission.")
                return {"role":role}
            app=FastAPI()
            app.include_router(maps.build_router(connection,lambda c,r:user,membership,lambda *args:None))
            client=TestClient(app)
            path=f"/api/v2/organizations/{org}/pipelines"
            self.assertEqual(client.post(path,json=payload()).status_code,expected)
            if role is None:
                self.assertEqual(client.get(path).status_code,404)
                self.assertEqual(client.get(path+"/"+str(pipeline)).status_code,404)
        conn.execute.assert_not_called()

    def test_map_pages_exist_and_require_no_third_party_scripts(self):
        client=TestClient(v2.app)
        r=client.get("/maps")
        self.assertEqual(r.status_code,200)
        self.assertIn("Pipeline maps",r.text)
        self.assertIn("script-src 'self'",r.headers["content-security-policy"])
        self.assertEqual(client.get("/v2-maps.js").status_code,200)
        self.assertEqual(client.get("/v2-maps.css").status_code,200)


if __name__=="__main__":unittest.main()
