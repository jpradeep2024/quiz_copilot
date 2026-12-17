"""Local-only web server. Run: python -m copilot.server"""
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .gemini import make_pipeline
from .pipeline import PipelineError

STATIC = Path(__file__).parent / "static"
FILES = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
         "/style.css": ("style.css", "text/css")}
MAX_BODY = 6_000_000


def load_env(path=Path(__file__).parent.parent / ".env"):
    if path.exists():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            key, sep, value = line.strip().partition("=")
            if sep and not key.startswith("#") and value.strip():
                os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


def make_server(pipeline, port):
    class Handler(BaseHTTPRequestHandler):
        def _host_ok(self):
            # Blocks DNS-rebinding: only our own loopback names are accepted.
            p = self.server.server_address[1]
            return self.headers.get("Host") in (f"127.0.0.1:{p}", f"localhost:{p}")

        def _send(self, code, body, ctype="application/json"):
            data = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", f"{ctype}; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Security-Policy", "default-src 'self'")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if not self._host_ok() or self.path not in FILES:
                return self._send(404, {"error": "Not found"})
            name, ctype = FILES[self.path]
            self._send(200, (STATIC / name).read_bytes(), ctype)

        def do_POST(self):
            # Other websites must not be able to spend your API credits.
            origin = self.headers.get("Origin")
            if (not self._host_ok() or origin != f"http://{self.headers.get('Host')}"
                    or self.headers.get("Content-Type") != "application/json"):
                return self._send(403, {"error": "Forbidden"})
            if self.path != "/api/analyze":
                return self._send(404, {"error": "Not found"})
            try:
                length = int(self.headers.get("Content-Length", 0))
                if not 0 < length <= MAX_BODY:
                    return self._send(413, {"error": "Screenshot too large."})
                body = json.loads(self.rfile.read(length))
                self._send(200, pipeline.analyze(body["image"], force=bool(body.get("force"))))
            except PipelineError as e:
                self._send(502, {"error": str(e)})
            except (KeyError, TypeError, ValueError):
                self._send(400, {"error": "Bad request."})
            except Exception as e:  # keep serving; never leak details to the page
                print(f"Unexpected error: {type(e).__name__}: {e}", file=sys.stderr)
                self._send(500, {"error": "Unexpected error. See the terminal."})

        def log_message(self, *args):
            pass

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def main():
    load_env()
    pipeline = make_pipeline()
    port = int(os.getenv("PORT", "8765"))
    server = make_server(pipeline, port)
    print(f"Using {type(pipeline).__name__.replace('Pipeline', '') or 'Claude'}.")
    print(f"Quiz Copilot running at http://127.0.0.1:{port}  (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
