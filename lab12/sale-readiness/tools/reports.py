"""Save actual workflow results and expose metrics, without changing a sale."""
import json
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from prometheus_client import Counter, Gauge, generate_latest, CONTENT_TYPE_LATEST

ROOT = Path("/reports")
ROOT.mkdir(exist_ok=True)
CHECKS = Counter("sale_checks_total", "Saved readiness checks", ["decision"])
LAST = Gauge("sale_last_duration_seconds", "Duration of last saved check")
for decision in ("ready", "hold", "review"):
    CHECKS.labels(decision)
# Restore counters from saved executions after restarting the report service.
for path in sorted(ROOT.glob("*.json"), key=lambda p: int(p.stem) if p.stem.isdigit() else -1):
    if path.stem.isdigit():
        saved = json.loads(path.read_text())
        CHECKS.labels(saved["decision"]).inc()
        LAST.set(saved["duration_seconds"])

def find_dict(value, field):
    if isinstance(value, str):
        try:
            return find_dict(json.loads(value), field)
        except (ValueError, TypeError):
            return None
    if isinstance(value, dict):
        if field in value:
            return value
        for child in value.values():
            found = find_dict(child, field)
            if found is not None:
                return found
    if isinstance(value, list):
        for child in value:
            found = find_dict(child, field)
            if found is not None:
                return found
    return None

def validate(payload):
    cid = payload["campaign_id"]
    trace = payload.get("steps", [])
    evidence = {}
    for name, field in (("get_campaign", "required_units"),
                        ("get_stock", "stock_ok"),
                        ("get_service_health", "services_ok")):
        observation = find_dict(payload.get("tool_results", {}).get(name), field)
        if observation and observation.get("campaign_id") == cid:
            evidence[name] = observation
    for step in trace:
        tool = str(step.get("action", {}).get("tool", ""))
        for name, field in (("get_campaign", "required_units"),
                            ("get_stock", "stock_ok"),
                            ("get_service_health", "services_ok")):
            if tool.endswith(name):
                observation = find_dict(step.get("observation"), field)
                if observation and observation.get("campaign_id") == cid:
                    evidence[name] = observation
    expected = None
    if len(evidence) == 3:
        expected = "ready" if (evidence["get_stock"]["stock_ok"] and
                               evidence["get_service_health"]["services_ok"]) else "hold"
    model = str(payload.get("model_output", "")).strip()
    labels = {s.lower() for s in re.findall(r"\b(READY|HOLD|REVIEW)\b", model, flags=re.I)}
    model_status = next(iter(labels)) if len(labels) == 1 else "review"
    # A failed deterministic check always blocks a campaign, regardless of the LLM.
    decision = "hold" if expected == "hold" else ("ready" if expected == "ready" and model_status == "ready" else "review")
    return dict(campaign_id=cid, decision=decision, expected=expected,
                model_status=model_status, model_output=model, tool_evidence=evidence,
                duration_seconds=round(float(payload["duration_seconds"]), 3),
                execution_id=str(payload["execution_id"]),
                source="synthetic campaign snapshot", action="recommendation only")

class Handler(BaseHTTPRequestHandler):
    def reply(self, status, body, mime="application/json"):
        if isinstance(body, dict):
            body = json.dumps(body, ensure_ascii=False, indent=2).encode()
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/metrics":
            return self.reply(200, generate_latest(), CONTENT_TYPE_LATEST)
        return self.reply(404, {"error": "not found"})

    def do_POST(self):
        if self.path != "/reports":
            return self.reply(404, {"error": "not found"})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length < 2000000:
                raise ValueError("invalid size")
            item = json.loads(self.rfile.read(length))
            eid = str(item["execution_id"])
            if not re.fullmatch(r"[0-9]+", eid):
                raise ValueError("invalid execution ID")
            if item["campaign_id"] not in {"TM-WINTER-01", "TM-WINTER-02"}:
                raise ValueError("invalid campaign ID")
            result = validate(item)
            target = ROOT / (eid + ".json")
            if target.exists():
                return self.reply(200, json.loads(target.read_text()))
            target.write_text(json.dumps(result, indent=2, ensure_ascii=False))
            CHECKS.labels(result["decision"]).inc()
            LAST.set(result["duration_seconds"])
            print("Saved report", eid, result["decision"], flush=True)
            return self.reply(200, result)
        except (ValueError, KeyError, TypeError) as err:
            return self.reply(400, {"error": str(err)})

ThreadingHTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
