import os
import unittest
from contextlib import contextmanager
from unittest.mock import MagicMock, patch
from uuid import uuid4
from backend import v2_email as email
from fastapi.testclient import TestClient
from fastapi import FastAPI
from backend import v2_notifications

CFG=("fake-test-key","sender@example.invalid","https://pipewatch-v2-dev.onrender.com")


class EmailTests(unittest.TestCase):
    def test_disabled_by_default(self):
        with patch.dict(os.environ,{},clear=True):
            self.assertIsNone(email.config())
            c=MagicMock()
            email.queue_email(c,uuid4(),uuid4())
            c.execute.assert_not_called()

    def test_queue_is_verified_opt_in_and_unique(self):
        with patch.object(email,"config",return_value=CFG):
            c=MagicMock();org,i=uuid4(),uuid4()
            email.queue_email(c,org,i)
            query,args=c.execute.call_args.args
            self.assertEqual(args,(i,org))
            self.assertIn("p.email AND u.email_verified_at IS NOT NULL",query)
            self.assertIn("ON CONFLICT",query)

    def test_claim_uses_global_limit_and_no_retry(self):
        c=MagicMock();c.execute.return_value.fetchone.return_value={"n":100}
        self.assertIsNone(email.claim(c,uuid4()))
        self.assertEqual(c.execute.call_count,3)
        c.reset_mock()
        row={"id":uuid4()}
        c.execute.return_value.fetchone.side_effect=[{"n":0},row]
        org=uuid4()
        self.assertEqual(email.claim(c,org),row)
        self.assertIn("n.attempts=0",c.execute.call_args_list[-2].args[0])
        self.assertIn("SET attempts=1",c.execute.call_args.args[0])
        self.assertEqual(c.execute.call_args.args[1],(row["id"],org))

    def test_provider_request_minimal_and_idempotent(self):
        row={"id":uuid4(),"org_id":uuid4(),"pipeline_id":uuid4(),"section_no":2,"email":"recipient@example.invalid"}
        with patch.object(email.httpx,"post") as post:
            post.return_value.status_code=201
            self.assertTrue(email.send(CFG,row))
            kwargs=post.call_args.kwargs
            self.assertEqual(post.call_args.args[0],email.ENDPOINT)
            self.assertEqual(kwargs["headers"]["api-key"],CFG[0])
            self.assertEqual(kwargs["json"]["to"],[{"email":row["email"]}])
            self.assertEqual(kwargs["json"]["headers"]["idempotencyKey"],str(row["id"]))
            self.assertIn("synthetic training data",kwargs["json"]["textContent"])
            self.assertNotIn(CFG[0],kwargs["json"]["textContent"])
            post.return_value.status_code=429
            self.assertFalse(email.send(CFG,row))

    def test_dispatch_records_result_without_retry(self):
        row={"id":uuid4()}
        c=MagicMock();org=uuid4()
        @contextmanager
        def conn():yield c
        for accepted in (True,False):
            c.reset_mock()
            with patch.object(email,"config",return_value=CFG),patch.object(email,"claim",side_effect=[row,None]),patch.object(email,"send",return_value=accepted) as send:
                email.dispatch(conn,org)
                send.assert_called_once()
                self.assertEqual(c.execute.call_args.args[1],("sent" if accepted else "failed",accepted,row["id"],org))

    @unittest.skip("Email preference API paused; not registered in this release")
    def test_email_preference_requires_configuration_and_verification(self):
        c=MagicMock();uid,org=uuid4(),uuid4()
        @contextmanager
        def conn():yield c
        app=FastAPI()
        app.include_router(v2_notifications.build_router(conn,lambda *_:{"id":uid},lambda *_:None))
        client=TestClient(app);path=f"/api/v2/organizations/{org}/notifications/preferences"
        with patch.object(email,"config",return_value=None):
            self.assertEqual(client.post(path,json={"in_app":True,"email":True}).status_code,409)
        with patch.object(email,"config",return_value=CFG):
            c.execute.return_value.fetchone.return_value={"verified":False}
            self.assertEqual(client.post(path,json={"in_app":True,"email":True}).status_code,403)
            c.execute.return_value.fetchone.return_value={"verified":True}
            self.assertEqual(client.post(path,json={"in_app":True,"email":True}).json(),{"in_app":True,"email":True})
            self.assertEqual(client.post(path,json={"in_app":True,"email":False}).status_code,200)
            self.assertIn("attempts=0",c.execute.call_args.args[0])

if __name__=="__main__":unittest.main()
