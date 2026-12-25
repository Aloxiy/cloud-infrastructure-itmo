import asyncio
import logging
import os
import time

import httpx
import structlog
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.trace import Status, StatusCode
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

SERVICE_NAME = os.getenv("OTEL_SERVICE_NAME", "orders-api")
OTLP_ENDPOINT = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://jaeger:4318")
if not OTLP_ENDPOINT.endswith("/v1/traces"):
    OTLP_ENDPOINT = OTLP_ENDPOINT.rstrip("/") + "/v1/traces"
SELF_URL = os.getenv("SELF_URL", "http://orders-api:8000")

resource = Resource.create({"service.name": SERVICE_NAME})
provider = TracerProvider(resource=resource)
provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=OTLP_ENDPOINT)))
trace.set_tracer_provider(provider)
tracer = trace.get_tracer(SERVICE_NAME)


def add_trace_id(logger, method_name, event_dict):
    span = trace.get_current_span()
    ctx = span.get_span_context() if span else None
    event_dict["trace_id"] = format(ctx.trace_id, "032x") if ctx and ctx.trace_id else None
    return event_dict


structlog.configure(
    processors=[
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.add_log_level,
        add_trace_id,
        structlog.processors.JSONRenderer(),
    ],
    wrapper_class=structlog.make_filtering_bound_logger(logging.INFO),
    logger_factory=structlog.PrintLoggerFactory(),
)
log = structlog.get_logger()

REQUEST_COUNT = Counter(
    "http_requests_total",
    "Total HTTP requests",
    ["method", "handler", "status"],
)
REQUEST_DURATION = Histogram(
    "http_request_duration_seconds",
    "HTTP request duration in seconds",
    ["handler"],
    buckets=(0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0),
)
ORDERS_CREATED = Counter(
    "orders_created_total",
    "Orders created by status",
    ["status"],
)

ORDERS = {
    1: {"id": 1, "status": "pending", "total": 12990},
    2: {"id": 2, "status": "shipped", "total": 4490},
}
CATALOG = [
    {"id": 1, "name": "Смартфон", "price": 12990},
    {"id": 2, "name": "Наушники", "price": 4490},
    {"id": 3, "name": "Ноутбук", "price": 59990},
]

app = FastAPI()
FastAPIInstrumentor.instrument_app(app, excluded_urls="/metrics,/health")


@app.middleware("http")
async def metrics_middleware(request: Request, call_next):
    if request.url.path in ("/metrics", "/metrics/", "/health"):
        return await call_next(request)
    started = time.time()
    response = await call_next(request)
    elapsed = time.time() - started
    route = request.scope.get("route")
    handler = route.path if route else request.url.path
    status_class = f"{response.status_code // 100}xx"
    REQUEST_COUNT.labels(request.method, handler, status_class).inc()
    REQUEST_DURATION.labels(handler).observe(elapsed)
    return response


@app.get("/api/catalog")
async def catalog():
    log.info("catalog_requested", items=len(CATALOG))
    return JSONResponse(CATALOG)


@app.post("/api/orders")
async def create_order():
    order_id = len(ORDERS) + 1
    ORDERS[order_id] = {"id": order_id, "status": "pending", "total": 12990}
    ORDERS_CREATED.labels(status="success").inc()
    log.info("order_created", order_id=order_id)
    return JSONResponse(ORDERS[order_id])


@app.get("/api/orders/{order_id}")
async def get_order(order_id: int):
    order = ORDERS.get(order_id)
    if not order:
        log.warning("order_not_found", order_id=order_id)
        return JSONResponse({"error": "not found"}, status_code=404)
    log.info("order_fetched", order_id=order_id)
    return JSONResponse(order)


@app.post("/api/orders/fail")
async def fail_order():
    with tracer.start_as_current_span("create-error") as span:
        span.set_status(Status(StatusCode.ERROR, "simulated failure"))
        span.set_attribute("error.kind", "simulated")
        ORDERS_CREATED.labels(status="failed").inc()
        log.error("order_failed", reason="simulated")
    return JSONResponse({"error": "internal server error"}, status_code=500)


@app.post("/api/orders/slow")
async def slow_order():
    with tracer.start_as_current_span("slow-dependency") as span:
        span.set_attribute("delay.seconds", 2.5)
        await asyncio.sleep(2.5)
    log.info("slow_order_done", delay=2.5)
    return JSONResponse({"status": "ok", "delay": 2.5})


async def _load_burst():
    async with httpx.AsyncClient(base_url=SELF_URL, timeout=5) as client:
        await asyncio.gather(*[client.get("/api/catalog") for _ in range(50)], return_exceptions=True)
    log.info("load_burst_done", requests=50)


@app.post("/api/orders/load")
async def load_orders():
    asyncio.create_task(_load_burst())
    log.info("load_burst_started", requests=50)
    return JSONResponse({"status": "burst started", "requests": 50})


@app.get("/metrics")
async def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.get("/health")
async def health():
    return JSONResponse({"status": "ok"})


@app.get("/", response_class=HTMLResponse)
async def index():
    return """
    <html><body>
      <h1>ТехноМаркет — Orders API</h1>
      <p>Кнопки для провокации сценариев:</p>
      <button onclick="fetch('/api/orders/fail', {method:'POST'}).then(r=>r.text()).then(t=>alert(t))">Создать ошибку</button>
      <button onclick="fetch('/api/orders/slow', {method:'POST'}).then(r=>r.text()).then(t=>alert(t))">Создать задержку</button>
      <button onclick="fetch('/api/orders/load', {method:'POST'}).then(r=>r.text()).then(t=>alert(t))">Нагрузка</button>
    </body></html>
    """
