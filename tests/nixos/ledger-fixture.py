"""Isolated NixOS VM: only accept the ledger read with the synthetic runtime cookie."""
import json
import ssl
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path("/run/glados-fixture")


class Ledger(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != "/api/user/points" or self.headers.get("Cookie") != "gld:sess=fixture; gld:sess.sig=demo":
            self.send_error(403)
            return
        body = json.dumps({"points": 7, "history": [
            {"time": int(time.time() * 1000), "business": "system:checkin", "change": 7}
        ]}).encode()
        with (ROOT / "reads").open("a") as reads:
            reads.write("GET /api/user/points\n")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


with HTTPServer(("127.0.0.1", 443), Ledger) as server:
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.load_cert_chain(ROOT / "cert.pem", ROOT / "key.pem")
    server.socket = tls.wrap_socket(server.socket, server_side=True)
    server.serve_forever()
