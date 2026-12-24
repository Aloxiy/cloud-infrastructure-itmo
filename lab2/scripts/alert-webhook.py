import json
import logging
from http.server import BaseHTTPRequestHandler, HTTPServer

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
log = logging.getLogger("alert-webhook")


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(length)
        try:
            data = json.loads(body)
            for alert in data.get("alerts", []):
                log.info(
                    "ALERT %s status=%s labels=%s summary=%s",
                    alert.get("labels", {}).get("alertname"),
                    alert.get("status"),
                    alert.get("labels"),
                    alert.get("annotations", {}).get("summary"),
                )
        except Exception as exc:
            log.error("failed to parse alert: %s; raw=%s", exc, body)
        self.send_response(200)
        self.end_headers()

    def log_message(self, fmt, *args):
        pass


HTTPServer(("0.0.0.0", 9000), Handler).serve_forever()
