"""Reusable Prometheus metrics registry and ASGI HTTP instrumentation middleware.

Lives in app.platform and imports zero business modules (enforced by import-linter).
Never attach high-cardinality or PII labels (empresa_id, email, product, UUID, JWT, message).
"""
import time

from fastapi import Request, Response
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    Histogram,
    generate_latest,
)
from starlette.middleware.base import BaseHTTPMiddleware

METRICS_REGISTRY = CollectorRegistry()

HTTP_REQUESTS_TOTAL = Counter(
    "http_requests_total",
    "Total HTTP requests processed by method, templated route, and HTTP status code.",
    ["method", "route", "status_code"],
    registry=METRICS_REGISTRY,
)

HTTP_REQUEST_DURATION_SECONDS = Histogram(
    "http_request_duration_seconds",
    "HTTP request latency in seconds by method and templated route.",
    ["method", "route"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.3, 0.5, 1.0, 2.5, 5.0, 10.0),
    registry=METRICS_REGISTRY,
)

SALES_COMPLETED_TOTAL = Counter(
    "sales_completed_total",
    "Total completed POS sales persisted successfully.",
    registry=METRICS_REGISTRY,
)

CHECKOUT_PHASES = frozenset({"tenancy", "sale_initialize", "stock_lock", "commit"})

CHECKOUT_PHASE_DURATION_SECONDS = Histogram(
    "checkout_phase_duration_seconds",
    "Checkout latency by fixed internal phase without tenant or customer labels.",
    ["phase"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.3, 0.5, 1.0, 2.5, 5.0, 10.0),
    registry=METRICS_REGISTRY,
)


def record_sale_completed() -> None:
    """Increment the global completed sales counter after a committed checkout."""
    SALES_COMPLETED_TOTAL.inc()


def record_checkout_phase_duration(phase: str, elapsed_seconds: float) -> None:
    """Observe one approved checkout phase while preventing label cardinality leaks."""
    if phase not in CHECKOUT_PHASES:
        raise ValueError(f"Fase de checkout inválida: {phase}")
    CHECKOUT_PHASE_DURATION_SECONDS.labels(phase=phase).observe(elapsed_seconds)


def render_prometheus_metrics() -> tuple[bytes, str]:
    """Serialize the application Prometheus registry in text exposition format."""
    return generate_latest(METRICS_REGISTRY), CONTENT_TYPE_LATEST


class PrometheusMetricsMiddleware(BaseHTTPMiddleware):
    """Record HTTP request counts and latency histograms using templated routes only."""

    async def dispatch(self, request: Request, call_next) -> Response:
        method = request.method
        start = time.perf_counter()
        status_code = 500
        try:
            response: Response = await call_next(request)
            status_code = response.status_code
            return response
        finally:
            elapsed = time.perf_counter() - start
            route_obj = request.scope.get("route")
            route_template = getattr(route_obj, "path", None) or "unmatched"
            HTTP_REQUEST_DURATION_SECONDS.labels(
                method=method,
                route=route_template,
            ).observe(elapsed)
            HTTP_REQUESTS_TOTAL.labels(
                method=method,
                route=route_template,
                status_code=str(status_code),
            ).inc()
