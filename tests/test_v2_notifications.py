"""Notification authorization and transactional query behavior."""
import unittest
from contextlib import contextmanager
from unittest.mock import MagicMock
from uuid import uuid4
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from backend import v2, v2_notifications as alerts


class NotificationTests(unittest.TestCase):
    def setUp(self):
        self.org,self.uid,self.nid=uuid4(),uuid4(),uuid4()
        self.conn=MagicMock()
        @contextmanager
        def connection():yield self.conn
        def membership(c,org,user):
            if org!=self.org:raise HTTPException(404,"Organization not found.")
        app=FastAPI()
        app.include_router(alerts.build_router(connection,lambda c,r:{"id":self.uid},membership))
        self.client=TestClient(app)
        self.path=f"/api/v2/organizations/{self.org}/notifications"

    def test_delivery_scoped_and_idempotent(self):
        alerts.deliver_in_app(self.conn,self.org,self.nid)
        q,args=self.conn.execute.call_args.args
        self.assertIn("COALESCE(p.in_app,true)",q)
        self.assertIn("ON CONFLICT",q)
        self.assertEqual(args,(self.nid,self.org))

    def test_mark_read_scoped_to_recipient(self):
        self.conn.execute.return_value.fetchone.return_value=None
        self.assertEqual(self.client.post(self.path+f"/{self.nid}/read").status_code,404)
        q,args=self.conn.execute.call_args.args
        self.assertIn("recipient_user_id=%s",q)
        self.assertEqual(args,(self.org,self.uid,self.nid))

    def test_other_org_no_database_access(self):
        path=f"/api/v2/organizations/{uuid4()}/notifications"
        for suffix in ("","/unread"):
            self.assertEqual(self.client.get(path+suffix).status_code,404)
        self.assertEqual(self.client.post(path+"/preferences",json={"in_app":False}).status_code,404)
        self.assertEqual(self.client.post(path+"/read-all").status_code,404)
        self.assertEqual(self.client.post(path+f"/{self.nid}/read").status_code,404)
        self.conn.execute.assert_not_called()

    def test_preferences_and_read_all(self):
        self.assertEqual(self.client.post(self.path+"/preferences",json={"in_app":False}).json(),{"in_app":False})
        self.assertEqual(self.conn.execute.call_args.args[1],(self.org,self.uid,False))
        self.assertEqual(self.client.post(self.path+"/preferences",json={"in_app":"false"}).status_code,422)
        self.conn.execute.return_value.rowcount=3
        self.assertEqual(self.client.post(self.path+"/read-all").json(),{"marked":3})
        self.assertEqual(self.conn.execute.call_args.args[1],(self.org,self.uid))

    def test_ui(self):
        client=TestClient(v2.app)
        self.assertIn("Emergency notifications",client.get("/notifications").text)
        self.assertIn("notification-badge",client.get("/maps").text)
        self.assertIn("Emergency notifications",client.get("/").text)

if __name__=="__main__":unittest.main()
