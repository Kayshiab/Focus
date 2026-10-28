"""No-network tests. All OpenAI requests are mocked."""
from __future__ import annotations

import http.client
import json
import os
import threading
import unittest
from io import BytesIO
from unittest.mock import patch

import server


class MockProviderResponse:
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def read(self, *_):
        return b'{"value":"ek_test_short_lived","expires_at":1234567890}'


class LocalServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), server.VoiceHandler)
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.thread.join()

    def request(self, method, path, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.httpd.server_port)
        conn.request(method, path, headers=headers or {})
        response = conn.getresponse()
        result = response.status, response.read(), dict(response.getheaders())
        conn.close()
        return result

    def test_health_and_static_files(self):
        for path in ("/", "/app.js", "/style.css", "/health"):
            code, _, headers = self.request("GET", path)
            self.assertEqual(code, 200, path)
            self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertEqual(self.request("GET", "/.env")[0], 404)

    def test_bad_host_rejected(self):
        self.assertEqual(self.request("GET", "/", {"Host": "evil.test"})[0], 403)

    def test_same_origin_required(self):
        with patch.dict(os.environ, {"FOCUS_VOICE_DEV_PASSWORD": "long-local-password"}):
            self.assertEqual(self.request("POST", "/api/client-secret")[0], 403)
            self.assertEqual(self.request("POST", "/api/client-secret",
                             {"Origin": "http://evil.test"})[0], 403)

    def test_missing_password_and_key_fail_closed(self):
        host = f"127.0.0.1:{self.httpd.server_port}"
        h = {"Origin": f"http://{host}", "X-Focus-Dev-Password": "long-local-password"}
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(self.request("POST", "/api/client-secret", h)[0], 503)
        with patch.dict(os.environ, {"FOCUS_VOICE_DEV_PASSWORD": "long-local-password"}, clear=True):
            self.assertEqual(self.request("POST", "/api/client-secret", h)[0], 503)

    def test_unauthorized_does_not_call_openai(self):
        host = f"127.0.0.1:{self.httpd.server_port}"
        h = {"Origin": f"http://{host}", "X-Focus-Dev-Password": "wrong"}
        with patch.dict(os.environ, {"FOCUS_VOICE_DEV_PASSWORD": "long-local-password",
                                     "OPENAI_API_KEY": "sk-placeholder"}, clear=True):
            with patch.object(server, "urlopen") as call:
                self.assertEqual(self.request("POST", "/api/client-secret", h)[0], 401)
                call.assert_not_called()

    def test_server_only_key_and_minimal_ephemeral_response(self):
        host = f"127.0.0.1:{self.httpd.server_port}"
        h = {"Origin": f"http://{host}", "X-Focus-Dev-Password": "long-local-password"}
        with patch.dict(os.environ, {"FOCUS_VOICE_DEV_PASSWORD": "long-local-password",
                                     "OPENAI_API_KEY": "sk-placeholder"}, clear=True):
            with patch.object(server, "urlopen", return_value=MockProviderResponse()) as call:
                code, body, headers = self.request("POST", "/api/client-secret", h)
                self.assertEqual(code, 200)
                payload = json.loads(body)
                self.assertEqual(payload["value"], "ek_test_short_lived")
                self.assertNotIn(b"sk-placeholder", body)
                self.assertEqual(headers["Cache-Control"], "no-store")
                provider_req = call.call_args.args[0]
                self.assertIn("sk-placeholder", provider_req.get_header("Authorization"))
                provider_body = json.loads(provider_req.data)
                self.assertEqual(provider_body["session"]["model"], server.DEFAULT_MODEL)
                self.assertEqual(provider_body["session"]["audio"]["input"]
                                 ["turn_detection"]["type"], "semantic_vad")
                self.assertEqual(provider_body["session"]["tools"], [])

    def test_unsafe_model_rejected(self):
        with self.assertRaises(ValueError):
            server.session_config("made-up-model")


if __name__ == "__main__":
    unittest.main()
