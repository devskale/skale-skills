#!/usr/bin/env python3
"""Mock-Relay für die imagegen-Offline-Tests — deterministisch, ohne Netz.

Aufruf: mock_relay.py <config.json> <requests.log>

config.json wird je Anfrage neu gelesen (das Test-Skript schreibt es pro Fall um):
  {"catalog": ["modell-id", …] | null}   GET /v1/image/models/tu  (null → 404: kein Katalog)
  {"dead": {"provider@modell": "Meldung"}}   POST /v1/images/generations mit diesem Modell → 400
  {"auth": "reject"}                     jede Generierungs-Anfrage → 401 (unabhängig vom Token)
POST /v1/images/generations: Bearer sk-test-good → winziges PNG, sonst 401 (revoked token).
Jede Generierungs-Anfrage hängt ihr Modell als Zeile an requests.log.
"""
import http.server
import json
import sys
from pathlib import Path

PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
CONFIG, LOG = Path(sys.argv[1]), Path(sys.argv[2])


def config():
    return json.loads(CONFIG.read_text()) if CONFIG.exists() else {}


class Handler(http.server.BaseHTTPRequestHandler):
    def _send(self, status, payload):
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/v1/image/models/tu":
            catalog = config().get("catalog")
            if catalog is None:
                self._send(404, {"detail": "no catalog"})
            else:
                self._send(200, {"data": [{"id": m} for m in catalog]})
        elif self.path == "/v1/models":
            self._send(200, {"data": []})
        else:
            self._send(404, {"detail": "not found"})

    def do_POST(self):
        raw = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        body = json.loads(raw or b"{}")
        model = body.get("model", "")
        with LOG.open("a") as log:  # jede Anfrage zählt, auch eine abgelehnte
            log.write(model + "\n")
        if config().get("auth") == "reject" or self.headers.get("Authorization") != "Bearer sk-test-good":
            self._send(401, {"detail": "Unknown or revoked token. Request a current token from the operator."})
            return
        dead = config().get("dead", {})
        if model in dead:
            # Form wie beim echten Proxy: detail ist ein JSON-String mit eingebettetem error-Objekt.
            self._send(400, {"detail": json.dumps({"error": {"message": dead[model], "param": "model", "type": "invalid_request_error"}})})
            return
        self._send(200, {"data": [{"b64_json": PNG}]})

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    print(server.server_address[1], flush=True)
    server.serve_forever()
