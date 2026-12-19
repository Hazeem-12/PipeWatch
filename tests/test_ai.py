import json, os, tempfile, unittest, sys
from pathlib import Path
from unittest.mock import patch, MagicMock
from urllib.error import HTTPError
from fastapi.testclient import TestClient
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'backend'))
import main, gemini

REPORT = {'summary':'Simulated incident.', 'engineering_insight':'Flow and pressure exceed thresholds.', 'potential_impact':'Possible product loss if sustained.', 'review_points':['Review the recorded measurements.']}

class AnalystTests(unittest.TestCase):
    def test_api_and_isolation(self):
        with tempfile.TemporaryDirectory() as root, patch.dict(os.environ, {'GEMINI_API_KEY':'', 'GEMINI_MODEL':gemini.DEFAULT_MODEL}):
            main.DB = Path(root)/'test.sqlite3'
            with TestClient(main.app) as c:
                self.assertEqual(c.post('/api/incidents/1/analysis',json={}).status_code,401)
                data={'organization':'Demo Energy','name':'Operator','email':'demo@example.com','password':'DemoPass123!'}
                self.assertEqual(c.post('/api/register',json=data).status_code,201)
                org=c.get('/api/me').json()['org_id']
                self.assertEqual(c.post('/api/incidents/1/analysis',json={}).status_code,404)
                c.post('/api/simulation/leak',json={'section':3})
                with main.connection() as con:
                    state=main.load_state(con,org)
                    for _ in range(3): main.sample(state,con,org)
                    main.save_state(con,org,state)
                event=c.get('/api/incidents').json()[0]; path=f'/api/incidents/{event["id"]}/analysis'
                self.assertEqual(c.get(path).json(),{'configured':False,'analysis':None})
                self.assertEqual(c.post(path,json={}).status_code,503)
                with patch.dict(os.environ, {'GEMINI_API_KEY':'test-placeholder'}), patch.object(gemini,'generate',return_value=REPORT) as gen:
                    self.assertEqual(c.get(path).json()['configured'],True)
                    result=c.post(path,json={})
                    self.assertEqual(result.status_code,200,result.text)
                    self.assertEqual(result.json()['report'],REPORT)
                    self.assertEqual(c.get(path).json()['analysis'],result.json())
                    self.assertEqual(c.post(path,json={}).json(),result.json())
                    gen.assert_called_once()
                    snapshot=gen.call_args.args[0]
                    self.assertEqual(snapshot['section'],3)
                    self.assertEqual(snapshot['consecutive_samples'],3)
                    self.assertNotIn('email',snapshot)
                    self.assertNotIn('test-placeholder',result.text)
                    self.assertEqual(len(c.get('/api/incidents').json()),1)
                    self.assertEqual(c.get('/api/simulation').json()['sections'][2]['status'],'confirmed')
                    c.post('/api/simulation/leak',json={'section':None})
                    c.post(f'/api/incidents/{event["id"]}/resolve',json={})
                    c.post('/api/simulation/leak',json={'section':1})
                    with main.connection() as con:
                        state=main.load_state(con,org)
                        for _ in range(3): main.sample(state,con,org)
                        main.save_state(con,org,state)
                    new_id=c.get('/api/incidents').json()[0]['id']; new_path=f'/api/incidents/{new_id}/analysis'
                    self.assertEqual(c.post(new_path,json={}).status_code,429)
                    with main.connection() as con: con.execute('DELETE FROM ai_attempts')
                    gen.side_effect=gemini.GeminiError('Gemini temporarily unavailable.')
                    self.assertEqual(c.post(new_path,json={}).status_code,502)
                    self.assertIsNone(c.get(new_path).json()['analysis'])
                    self.assertEqual(c.get('/api/simulation').json()['sections'][0]['status'],'confirmed')
                    c.post('/api/logout',json={})
                    self.assertEqual(c.post('/api/register',json={**data,'email':'other@example.com'}).status_code,201)
                    self.assertEqual(c.get(path).status_code,404)
                    self.assertEqual(c.post(path,json={}).status_code,404)

    def test_http_contract(self):
        response=MagicMock();response.__enter__.return_value=response
        response.read.return_value=json.dumps({'candidates':[{'finishReason':'STOP','content':{'parts':[{'text':json.dumps(REPORT)}]}}]}).encode()
        with patch('urllib.request.build_opener') as opener:
            opener.return_value.open.return_value=response
            self.assertEqual(gemini.generate({'section':3},'test-placeholder',gemini.DEFAULT_MODEL),REPORT)
            req=opener.return_value.open.call_args.args[0]
            self.assertTrue(req.full_url.startswith('https://generativelanguage.googleapis.com/'))
            self.assertNotIn('test-placeholder',req.full_url)
            self.assertEqual(req.get_header('X-goog-api-key'),'test-placeholder')
            self.assertEqual(json.loads(req.data)['generationConfig']['responseMimeType'],'application/json')
            response.read.return_value=b'{"candidates":[]}'
            with self.assertRaises(gemini.GeminiError): gemini.generate({},'test-placeholder',gemini.DEFAULT_MODEL)
            opener.return_value.open.side_effect=HTTPError(req.full_url,429,'rate limit',{},None)
            with self.assertRaisesRegex(gemini.GeminiError,'quota'): gemini.generate({},'test-placeholder',gemini.DEFAULT_MODEL)

if __name__=='__main__': unittest.main()
