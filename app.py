import json
import logging
import os
import time
import uuid
from datetime import datetime, timezone

from flask import Flask, Response, g, jsonify, request
from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.flask import FlaskInstrumentor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, ConsoleSpanExporter
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest


class JsonFormatter(logging.Formatter):
    def format(self, record):
        payload = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "message": record.getMessage(),
        }
        for field in ("request_id", "method", "route", "status_code", "duration_ms", "trace_id"):
            value = getattr(record, field, None)
            if value is not None:
                payload[field] = value
        return json.dumps(payload, ensure_ascii=False)


def configure_logging(app):
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    app.logger.handlers.clear()
    app.logger.addHandler(handler)
    app.logger.setLevel(logging.INFO)
    app.logger.propagate = False


def configure_tracing():
    provider = TracerProvider(
        resource=Resource.create(
            {"service.name": os.getenv("OTEL_SERVICE_NAME", "projeto-docker")}
        )
    )
    endpoint = os.getenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT") or os.getenv(
        "OTEL_EXPORTER_OTLP_ENDPOINT"
    )
    if endpoint:
        if not endpoint.endswith("/v1/traces"):
            endpoint = f"{endpoint.rstrip('/')}/v1/traces"
        exporter = OTLPSpanExporter(endpoint=endpoint)
    else:
        exporter = ConsoleSpanExporter()

    provider.add_span_processor(BatchSpanProcessor(exporter))
    trace.set_tracer_provider(provider)


configure_tracing()
app = Flask(__name__)
configure_logging(app)
FlaskInstrumentor().instrument_app(app)

REQUEST_COUNT = Counter(
    "http_requests_total",
    "Total de requisições HTTP atendidas.",
    ("method", "route", "status_code"),
    namespace="projeto",
)
REQUEST_DURATION = Histogram(
    "http_request_duration_seconds",
    "Duração das requisições HTTP em segundos.",
    ("method", "route"),
    namespace="projeto",
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5),
)


@app.before_request
def start_request_measurement():
    g.request_id = uuid.uuid4().hex
    g.request_started_at = time.perf_counter()


@app.after_request
def finish_request(response):
    response.headers["X-Request-ID"] = g.get("request_id", uuid.uuid4().hex)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'"
    response.headers["Cache-Control"] = "no-store"

    if request.endpoint != "metrics":
        route = request.url_rule.rule if request.url_rule else "__unmatched__"
        method = request.method
        duration = time.perf_counter() - g.get("request_started_at", time.perf_counter())
        REQUEST_COUNT.labels(method, route, str(response.status_code)).inc()
        REQUEST_DURATION.labels(method, route).observe(duration)

        span_context = trace.get_current_span().get_span_context()
        trace_id = f"{span_context.trace_id:032x}" if span_context.is_valid else None
        app.logger.info(
            "http_request",
            extra={
                "request_id": g.get("request_id"),
                "method": method,
                "route": route,
                "status_code": response.status_code,
                "duration_ms": round(duration * 1000, 2),
                "trace_id": trace_id,
            },
        )
    return response


@app.route("/")
def index():
    return jsonify(mensagem="Olá, Docker!")


@app.route("/health")
def health():
    return jsonify(status="ok")


@app.route("/soma")
def soma():
    try:
        a = float(request.args["a"])
        b = float(request.args["b"])
    except (KeyError, ValueError):
        return jsonify(erro="Informe os parâmetros numéricos 'a' e 'b'"), 400
    return jsonify(resultado=a + b)


@app.route("/metrics")
def metrics():
    return Response(generate_latest(), mimetype=CONTENT_TYPE_LATEST)
