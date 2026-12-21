"""V2 unit tests. Live integration is opt-in and targets only a disposable development API."""
import os
import unittest
from contextlib import contextmanager
from unittest.mock import patch
from uuid import uuid4
from fastapi.testclient import TestClient
from fastapi import HTTPException

from backend import v2, v2_db

class Result:
    def __init__(self,row=None,rows=None):
        self.row=row
        self.rows=rows or []
    def fetchone(self): return self.row
    def fetchall(self): return self.rows

class FakeConnection:
    def __init__(self, member_row=None):
        self.member_row=member_row
        self.queries=[]
    def execute(self, sql, params=()):
        self.queries.append((" ".join(sql.split()),params))
        if "FROM pipewatch.sessions s" in sql:
            return Result(None)
        if "FROM pipewatch.memberships m" in sql:
            return Result(self.member_row)
        if "to_regclass" in sql:
            return Result({"db":"pipewatch2","schema_ready":True,"postgis":True})
        return Result()

class V2Tests(unittest.TestCase):
    def setUp(self):
        v2.AUTH_ATTEMPTS.clear()
        self.client=TestClient(v2.app, base_url="https://pipewatch2.example")

    def test_password_hash_and_tokens(self):
        hashed=v2.hash_password("Th1s-is-test-only")
        self.assertNotIn("Th1s-is-test-only",hashed)
        self.assertTrue(v2.verify_password("Th1s-is-test-only",hashed))
        self.assertFalse(v2.verify_password("incorrect",hashed))
        self.assertFalse(v2.verify_password("incorrect",None))
        self.assertEqual(len(v2.token_hash("opaque-token")),64)

    def test_database_missing_fails_closed(self):
        with patch.dict(os.environ, {"DATABASE_URL":""}):
            self.assertEqual(self.client.get("/api/v2/health").status_code,503)
        with patch.dict(os.environ, {"DATABASE_URL":"postgresql://user:ignored@host/otherdb"}):
            with self.assertRaises(RuntimeError): v2_db.database_url()

    def test_health_response_does_not_expose_database_metadata(self):
        @contextmanager
        def conn(): yield FakeConnection()
        with patch.object(v2,"connection",conn):
            r=self.client.get("/api/v2/health")
        self.assertEqual(r.status_code,200)
        self.assertEqual(r.json()["database"],"postgresql")
        self.assertNotIn("db",r.json())
        self.assertEqual(r.headers["cache-control"],"no-store")

    def test_invalid_request_does_not_echo_password(self):
        invalid=self.client.post("/api/v2/auth/register",json={
            "name":"Example", "email":"invalid", "password":"secret", "organization":"Example"
        })
        self.assertEqual(invalid.status_code,422)
        self.assertNotIn('"input"',invalid.text)
        self.assertNotIn("secret",invalid.text)

    def test_cross_origin_blocked(self):
        with patch.dict(os.environ,{"PIPEWATCH_V2_APP_ORIGIN":"https://pipewatch2.example"}):
            r=self.client.post("/api/v2/auth/logout",headers={"origin":"https://other.example"})
        self.assertEqual(r.status_code,403)

    def test_missing_session(self):
        @contextmanager
        def conn(): yield FakeConnection()
        with patch.object(v2,"connection",conn):
            self.assertEqual(self.client.get("/api/v2/me").status_code,401)
            self.client.cookies.set(v2.COOKIE,"fake-token")
            self.assertEqual(self.client.get("/api/v2/me").status_code,401)

    def test_membership_scope_and_role_enforcement(self):
        user,org=uuid4(),uuid4()
        c=FakeConnection()
        with self.assertRaises(HTTPException) as ex:
            v2.org_membership(c,org,user)
        self.assertEqual(ex.exception.status_code,404)
        self.assertEqual(c.queries[-1][1],(org,user))
        c=FakeConnection({"id":org,"name":"Test","role":"viewer"})
        with self.assertRaises(HTTPException) as ex:
            v2.org_membership(c,org,user,("admin",))
        self.assertEqual(ex.exception.status_code,403)
        self.assertEqual(v2.org_membership(c,org,user)["role"],"viewer")

    def test_cookie_and_hash_only_persistence(self):
        from fastapi import Response
        conn=FakeConnection()
        response=Response()
        v2.set_session(conn,response,uuid4())
        cookie=response.headers["set-cookie"]
        self.assertIn("HttpOnly",cookie)
        self.assertIn("SameSite=strict",cookie)
        if v2.PUBLIC:
            self.assertIn("Secure",cookie)
        token=cookie.split("=",1)[1].split(";",1)[0]
        self.assertEqual(conn.queries[0][1][0],v2.token_hash(token))
        self.assertNotIn(token,str(conn.queries))

if __name__=="__main__":
    unittest.main()
