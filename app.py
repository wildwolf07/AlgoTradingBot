import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from demo import ready
from session import Session

current = None
worker = None
HOST = "127.0.0.1:8791"


class App(BaseHTTPRequestHandler):
    def send(self, data, kind="application/json", status=200):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(data if isinstance(data, bytes) else json.dumps(data).encode())

    def do_GET(self):
        if self.headers.get("Host") != HOST:
            return self.send_error(403)
        if self.path == "/":
            return self.send(
                Path("index.html").read_bytes(), "text/html; charset=utf-8"
            )
        if self.path == "/lab":
            return self.send(Path("lab.html").read_bytes(), "text/html; charset=utf-8")
        if self.path == "/research":
            return self.send(
                {
                    k: json.loads(Path(k + ".json").read_text())
                    for k in ("study", "ticks", "micro", "fresh")
                }
            )
        if self.path == "/state":
            return self.send(
                {"demo": ready(), "session": current.state if current else None}
            )
        self.send_error(404)

    def do_POST(self):
        global current, worker
        if (
            self.headers.get("Host") != HOST
            or self.headers.get("Origin") != "http://" + HOST
        ):
            return self.send_error(403)
        if self.path == "/stop" and current:
            current.stop.set()
            return self.send({})
        if self.path != "/start":
            return self.send_error(404)
        if worker and worker.is_alive():
            return self.send({"error": "Session in progress"}, status=409)
        try:
            n = int(self.headers.get("Content-Length", 0))
            if not 0 < n <= 4096:
                raise ValueError("Invalid request")
            current = Session(json.loads(self.rfile.read(n)))
        except (KeyError, ValueError, TypeError) as e:
            return self.send({"error": str(e)}, status=400)
        worker = threading.Thread(target=current.run)
        worker.start()
        self.send({})

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    print("http://" + HOST, flush=True)
    HTTPServer(("127.0.0.1", 8791), App).serve_forever()
