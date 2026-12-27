"""Google OIDC security behavior without live credentials or network."""
import json
import os
import time
import unittest
from contextlib import contextmanager
from urllib.parse import urlsplit, parse_qs
from unittest.mock import patch, MagicMock
from uuid import uuid4

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from fastapi import HTTPException

from backend import v2, v2_google as google

ENV = {"GOOGLE_CLIENT_ID":"test-client", "GOOGLE_CLIENT_SECRET":"test-secret",
       "PIPEWATCH_V2_APP_ORIGIN":"https://pipewatch2.example"}


class GoogleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.key = rsa.generate_private_key(public_exponent=65537,key_size=2048)
        jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(cls.key.public_key()))
        jwk.update(kid="test-key",use="sig",alg="RS256")
        cls.keys = {"keys":[jwk]}

    def setUp(self):
        self.env = patch.dict(os.environ, ENV)
        self.env.start()
        self.addCleanup(self.env.stop)
        self.client = TestClient(v2.app,base_url="https://pipewatch2.example",follow_redirects=False)
        v2.AUTH_ATTEMPTS.clear()

    def test_configuration_disabled_without_secret(self):
        with patch.dict(os.environ, {"GOOGLE_CLIENT_SECRET":""}):
            self.assertFalse(self.client.get("/api/v2/auth/config").json()["google_enabled"])
            self.assertEqual(self.client.get("/api/v2/auth/google/start").status_code,503)

    def test_start_pkce_and_secure_cookie(self):
        r = self.client.get("/api/v2/auth/google/start")
        self.assertEqual(r.status_code,303)
        query = parse_qs(urlsplit(r.headers["location"]).query)
        self.assertEqual(query["code_challenge_method"],["S256"])
        self.assertEqual(query["scope"],["openid email profile"])
        self.assertEqual(query["redirect_uri"],["https://pipewatch2.example/api/v2/auth/google/callback"])
        cookie = r.headers["set-cookie"].lower()
        self.assertIn("httponly",cookie)
        self.assertIn("secure",cookie)
        self.assertIn("samesite=lax",cookie)
        self.assertNotIn("test-secret",r.headers["location"])

    def test_expired_tampered_and_wrong_state(self):
        url, cookie = google.begin(google.config())
        state = parse_qs(urlsplit(url).query)["state"][0]
        context = google.validate_context(cookie,state,ENV["GOOGLE_CLIENT_SECRET"])
        self.assertEqual(len(context["nonce"]),43)
        for c,s,n in [(cookie,"wrong",None),(cookie+"x",state,None),
                      (cookie,state,context["created"]+601)]:
            with self.assertRaises(google.OAuthError):
                google.validate_context(c,s,ENV["GOOGLE_CLIENT_SECRET"],now=n)

    def claims(self, **override):
        data = dict(iss="https://accounts.google.com",aud="test-client",sub="subject",
                    nonce="nonce",iat=int(time.time()),exp=int(time.time())+60,
                    email="alice@example.test",email_verified=True)
        data.update(override)
        return data

    def token(self, **override):
        return jwt.encode(self.claims(**override),self.key,algorithm="RS256",headers={"kid":"test-key"})

    def test_real_jwt_signature_and_claim_validation(self):
        self.assertEqual(google.verify_id_token(self.token(),self.keys,"test-client","nonce")["sub"],"subject")
        for override in [dict(nonce="other"),dict(email_verified=False),dict(aud="other"),dict(iss="https://evil.test"),
                         dict(exp=1),dict(azp="other"),dict(sub=""),dict(email=None)]:
            with self.assertRaises(google.OAuthError):
                google.verify_id_token(self.token(**override),self.keys,"test-client","nonce")
        wrong_key = rsa.generate_private_key(public_exponent=65537,key_size=2048)
        bad = jwt.encode(self.claims(),wrong_key,algorithm="RS256",headers={"kid":"test-key"})
        with self.assertRaises(google.OAuthError):
            google.verify_id_token(bad,self.keys,"test-client","nonce")

    def test_invalid_callback_never_exchanges_code(self):
        self.client.get("/api/v2/auth/google/start")
        with patch.object(google,"exchange") as exchange:
            r = self.client.get("/api/v2/auth/google/callback?code=fake&state=wrong")
            self.assertEqual(r.headers["location"],"/?auth=failed")
            exchange.assert_not_called()

    def test_callback_creates_session_and_clears_state(self):
        start = self.client.get("/api/v2/auth/google/start")
        state = parse_qs(urlsplit(start.headers["location"]).query)["state"][0]
        @contextmanager
        def conn(): yield MagicMock()
        with patch.object(google,"exchange",return_value=self.claims()),patch.object(v2,"connection",conn),patch.object(v2,"google_account",return_value={"id":uuid4()}):
            r=self.client.get("/api/v2/auth/google/callback",params={"state":state,"code":"fake"})
        self.assertEqual(r.headers["location"],"/?auth=ok")
        self.assertIn(v2.COOKIE,r.headers["set-cookie"])
        self.assertIn("Max-Age=0",r.headers["set-cookie"])
        with patch.object(google,"exchange") as exchange:
            r = self.client.get("/api/v2/auth/google/callback",params={"state":state,"code":"fake"})
            self.assertEqual(r.headers["location"],"/?auth=failed")
            exchange.assert_not_called()

    def test_email_collision_does_not_link(self):
        conn=MagicMock()
        conn.execute.return_value.fetchone.side_effect=[None,{"id":uuid4()}]
        with self.assertRaises(HTTPException) as err:
            v2.google_account(conn,self.claims())
        self.assertEqual(err.exception.status_code,409)
        self.assertEqual(conn.execute.call_count,3)

    def test_existing_google_user_by_subject(self):
        conn=MagicMock()
        user={"id":uuid4(),"email":"original@example.test"}
        conn.execute.return_value.fetchone.return_value=user
        self.assertEqual(v2.google_account(conn,self.claims()),user)
        self.assertIn("google_subject",conn.execute.call_args.args[0])

    def test_new_google_account_has_workspace(self):
        conn=MagicMock()
        user={"id":uuid4(),"email":"alice@example.test"}
        conn.execute.return_value.fetchone.side_effect=[None,None,{"n":10},user]
        with patch.object(v2,"create_organization") as org:
            self.assertEqual(v2.google_account(conn,self.claims(name="Alice Example")),user)
            org.assert_called_once_with(conn,user["id"],"Alice Example workspace")

    def test_staging_login_page(self):
        landing=self.client.get("/")
        self.assertEqual(landing.status_code,200)
        self.assertIn("Protect pipelines",landing.text)
        result=self.client.get("/login")
        self.assertEqual(result.status_code,200)
        self.assertIn("Continue with Google",result.text)
        self.assertIn("Content-Security-Policy",result.headers)
        self.assertEqual(self.client.get("/v2-login.js").status_code,200)

if __name__=="__main__":
    unittest.main()
