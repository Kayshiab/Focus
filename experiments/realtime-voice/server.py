"""Tiny loopback-only Realtime voice demo; no dependency on Focus's task backend.

A local password gates issuance of a short-lived OpenAI Realtime client secret.
The permanent OPENAI_API_KEY never leaves this server. Not deployable as-is.
"""
from __future__ import annotations

import hmac
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent
API_URL = "https://api.openai.com/v1/realtime/client_secrets"
DEFAULT_MODEL = "gpt-realtime-2.1-mini"
# Changing these values requires updating tests and the threat model.
MODEL_ALLOWLIST = {"gpt-realtime-2.1-mini", "gpt-realtime-2.1"}
INSTRUCTIONS = (
    "You are Focus, a concise voice-first computer interface. You are a tool, "
    "not a companion. Respond clearly and briefly, with natural follow-ups. "
    "You have no access to email, calendars, live web, or device operations "
    "in this prototype. Never imply that you took an external action. "
    "If an action requires an integration, say it is not connected yet."
)


def session_config(model: str = DEFAULT_MODEL) -> dict:
    if model not in MODEL_ALLOWLIST:
        raise ValueError("Unsupported Realtime model")
    return {
        "expires_after": {"anchor": "created_at", "seconds": 60},
        "session": {
            "type": "realtime",
            "model": model,
            "instructions": INSTRUCTIONS,
            "tools": [],
            "audio": {
                "input": {
                    "turn_detection": {
                        "type": "semantic_vad",
                        "eagerness": "medium",
                        "create_response": True,
                        "interrupt_response": True,
                    }
                },
                "output": {"voice": "marin"},
            },
        },
    }


class SessionError(Exception):
    pass


def mint_client_secret(api_key: str, model: str = DEFAULT_MODEL) -> dict:
    """Return only the ephemeral credential; no logs or upstream error bodies."""
    payload = json.dumps(session_config(model)).encode("utf-8")
    request = Request(
        API_URL,
        data=payload,
        method="POST",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "OpenAI-Safety-Identifier": "focus-single-user-local-voice-prototype",
        },
    )
    try:
        with urlopen(request, timeout=12) as response:
            if response.status != 200:
                raise SessionError(f"Voice provider returned HTTP {response.status}")
            result = json.load(response)
    except HTTPError as exc:
        # An error body could contain sensitive provider information; never echo it.
        raise SessionError(f"Voice provider rejected the request (HTTP {exc.code})") from None
    except (URLError, TimeoutError, OSError, ValueError, UnicodeError):
        raise SessionError("Voice provider unavailable") from None
    if not isinstance(result, dict) or not isinstance(result.get("value"), str):
        raise SessionError("Voice provider returned an unexpected response")
    if not result["value"].startswith("ek_"):
        raise SessionError("Voice provider returned an invalid credential")
    return {"value": result["value"], "expires_at": result.get("expires_at")}


class VoiceHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    assets = {
        "/": ("index.html", "text/html; charset=utf-8"),
        "/app.js": ("app.js", "text/javascript; charset=utf-8"),
        "/style.css": ("style.css", "text/css; charset=utf-8"),
    }

    def _response(self, code: int, data: bytes, content_type: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; script-src 'self'; style-src 'self'; "
                         "connect-src 'self' https://api.openai.com; "
                         "media-src 'self' blob:; object-src 'none'; base-uri 'none'; "
                         "frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(data)

    def _json(self, code: int, obj: dict) -> None:
        self._response(code, json.dumps(obj).encode("utf-8"), "application/json")

    def _local_host(self) -> bool:
        # Reject remote/dns-rebinding Host headers, even if connected to loopback.
        return self.headers.get("Host", "") in {
            f"127.0.0.1:{self.server.server_port}",
            f"localhost:{self.server.server_port}",
        }

    def do_GET(self) -> None:
        if not self._local_host():
            self._json(403, {"error": "Localhost only"})
            return
        if self.path == "/health":
            self._json(200, {"status": "local-demo-ready"})
        elif self.path in self.assets:
            filename, mime = self.assets[self.path]
            self._response(200, (ROOT / filename).read_bytes(), mime)
        else:
            self._json(404, {"error": "Not found"})

    def do_POST(self) -> None:
        if not self._local_host():
            self._json(403, {"error": "Localhost only"})
            return
        # Browser requests must come from this exact local origin; no CORS.
        origin = self.headers.get("Origin")
        if origin != f"http://{self.headers.get('Host')}":
            self._json(403, {"error": "Same-origin request required"})
            return
        if self.path != "/api/client-secret":
            self._json(404, {"error": "Not found"})
            return
        if self.headers.get("Content-Length") not in (None, "0"):
            self._json(400, {"error": "Request body must be empty"})
            return
        password = os.environ.get("FOCUS_VOICE_DEV_PASSWORD")
        if not password or len(password) < 12:
            self._json(503, {"error": "Local development password not configured"})
            return
        supplied = self.headers.get("X-Focus-Dev-Password", "")
        if not hmac.compare_digest(supplied, password):
            self._json(401, {"error": "Incorrect development password"})
            return
        api_key = os.environ.get("OPENAI_API_KEY")
        if not api_key:
            self._json(503, {"error": "OPENAI_API_KEY not configured on server"})
            return
        try:
            secret = mint_client_secret(api_key,
                                        os.environ.get("FOCUS_VOICE_MODEL", DEFAULT_MODEL))
        except (SessionError, ValueError) as exc:
            # No API key, token, or upstream response body in the error string.
            self._json(502, {"error": str(exc)})
            return
        self._json(200, secret)

    def log_message(self, format: str, *args: object) -> None:
        # Avoid recording token-bearing headers or user-provided passwords.
        return


def main() -> None:
    port = int(os.environ.get("FOCUS_VOICE_PORT", "8765"))
    if not 1024 <= port <= 65535:
        raise SystemExit("Choose FOCUS_VOICE_PORT between 1024 and 65535")
    server = ThreadingHTTPServer(("127.0.0.1", port), VoiceHandler)
    print(f"Focus voice demo: http://127.0.0.1:{port}")
    print("Local prototype only. Stop the server when finished.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
