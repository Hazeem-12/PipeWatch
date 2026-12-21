import unittest
from unittest.mock import MagicMock, patch
from contextlib import contextmanager
from uuid import uuid4
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from backend import v2_ai as ai, v2
from backend.gemini import GeminiError

class AITests(unittest.TestCase):
    def test_provider_request_does_not_use_key_in_url_or_content(self):
        with patch.object(ai.httpx,"post") as post:
            response=post.return_value
            response.status_code=200;response.content=b"test"
            response.json.return_value={"candidates":[{"finishReason":"STOP","content":{"parts":[{"text":"A simulated leak."}]}}]}
            cfg=("example-key","gemini-3.5-flash-lite")
            self.assertEqual(ai.generate(cfg,[],"Explain section 2",{"source":"simulation"}),"A simulated leak.")
            self.assertNotIn(cfg[0],post.call_args.args[0])
            self.assertEqual(post.call_args.kwargs["headers"]["x-goog-api-key"],cfg[0])
            self.assertNotIn(cfg[0],str(post.call_args.kwargs["json"]))
            self.assertFalse(post.call_args.kwargs["follow_redirects"])
            response.status_code=429
            with self.assertRaises(GeminiError):ai.generate(cfg,[],"Test",None)

    def test_context_scoped_and_strips_identification(self):
        c=MagicMock();org,pid=uuid4(),uuid4()
        c.execute.return_value.fetchone.side_effect=[
            {"mode":"simulation"},{"state":{"last_sample_at":"2026-12-21","readings":[{"sequence_no":1,"flow_m3_h":120,"name":"Private","station_id":"private"}],"sections":[{"section_no":1,"status":"normal","upstream":"private"}]}}]
        c.execute.return_value.fetchall.return_value=[]
        ctx=ai.pipeline_context(c,org,pid)
        self.assertEqual(ctx["stations"][0]["flow_m3_h"],120)
        self.assertNotIn("Private",str(ctx));self.assertNotIn("private",str(ctx))
        for call in c.execute.call_args_list:self.assertEqual(call.args[1],(org,pid))

    def test_context_rejects_other_workspace_and_hardware(self):
        c=MagicMock();c.execute.return_value.fetchone.return_value=None
        with self.assertRaises(HTTPException) as exc:ai.pipeline_context(c,uuid4(),uuid4())
        self.assertEqual(exc.exception.status_code,404)
        c.execute.return_value.fetchone.return_value={"mode":"hardware_test"}
        with self.assertRaises(HTTPException) as exc:ai.pipeline_context(c,uuid4(),uuid4())
        self.assertEqual(exc.exception.status_code,409)

    def test_private_conversation_scope_and_consent(self):
        c=MagicMock();uid,org,cid=uuid4(),uuid4(),uuid4()
        @contextmanager
        def conn():yield c
        def member(c,o,u):
            if o!=org:raise HTTPException(404,"Not found")
        app=FastAPI()
        app.include_router(ai.build_router(conn,lambda *_:{"id":uid},member,lambda *_:None))
        client=TestClient(app);path=f"/api/v2/organizations/{org}/ai/conversations/{cid}"
        self.assertEqual(client.get(f"/api/v2/organizations/{uuid4()}/ai/conversations").status_code,404)
        c.execute.assert_not_called()
        c.execute.return_value.fetchone.return_value=None
        self.assertEqual(client.get(path).status_code,404)
        self.assertEqual(c.execute.call_args.args[1],(org,uid,cid))
        self.assertEqual(client.post(path+"/messages",json={"message":"Test"}).status_code,422)
        c.execute.return_value.fetchone.return_value={"id":cid}
        with patch.object(ai,"configuration",return_value=None):
            self.assertEqual(client.post(path+"/messages",json={"message":"Test","consent":True}).status_code,503)

    def test_ui(self):
        client=TestClient(v2.app)
        self.assertIn("How can I help",client.get("/assistant").text)
        self.assertIn("AI assistant",client.get("/maps").text)
        self.assertIn("AI assistant",client.get("/notifications").text)

if __name__=="__main__":unittest.main()
