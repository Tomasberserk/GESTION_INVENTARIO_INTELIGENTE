"""Reusable Prometheus metrics registry and ASGI HTTP instrumentation middleware.

Lives in app.platform and imports zero business modules (enforced by import-linter).
Never attach high-cardinality or PII labels (empresa_id, email, product, UUID, JWT, message).
"""
import math
import re
import time
from dataclasses import dataclass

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
HTTP_REQUEST_STARTED_AT = "metrics.request_started_at"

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
CHECKOUT_AUTH_DB_STAGES = frozenset({
    "connection_acquire", "user_lookup", "company_check", "sql_execute_total",
})
CHECKOUT_AUTH_DB_DURATION_SECONDS = Histogram(
    "checkout_auth_db_duration_seconds",
    "Opt-in auth database diagnostics; SQL overlaps ORM stages and is not additive.",
    ["stage"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.3, 0.5, 1.0, 2.5, 5.0, 10.0),
    registry=METRICS_REGISTRY,
)

CHECKOUT_PHASE_DURATION_SECONDS = Histogram(
    "checkout_phase_duration_seconds",
    "Checkout latency by fixed internal phase without tenant or customer labels.",
    ["phase"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.3, 0.5, 1.0, 2.5, 5.0, 10.0),
    registry=METRICS_REGISTRY,
)

CHECKOUT_AUTH_DURATION_SECONDS = Histogram(
    "checkout_auth_duration_seconds",
    "Authentication dependency latency for canonical POS checkout requests.",
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.3, 0.5, 1.0, 2.5, 5.0, 10.0),
    registry=METRICS_REGISTRY,
)

CHECKOUT_PRE_AUTH_DURATION_SECONDS = Histogram(
    "checkout_pre_auth_duration_seconds",
    "Time from HTTP middleware entry to checkout authentication, including preparation and waits.",
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.3, 0.5, 1.0, 2.5, 5.0, 10.0),
    registry=METRICS_REGISTRY,
)

_HISTOGRAM_BUCKET_PATTERN = re.compile(
    r"^(?P<name>checkout_(?:pre_auth|auth_db|auth|phase)_duration_seconds)_bucket"
    r"(?:\{(?P<labels>[^}]*)\})?\s+(?P<count>\S+)$"
)


@dataclass(frozen=True)
class CheckoutMetricSnapshot:
    """Cumulative fixed-label checkout histogram buckets from one metrics scrape."""

    auth_buckets: dict[float, float]
    phase_buckets: dict[str, dict[float, float]]
    pre_auth_buckets: dict[float, float]
    auth_db_buckets: dict[str, dict[float, float]]


def record_checkout_auth_db_duration(stage: str, elapsed_seconds: float) -> None:
    if stage not in CHECKOUT_AUTH_DB_STAGES:
        raise ValueError("Invalid auth DB timing stage")
    CHECKOUT_AUTH_DB_DURATION_SECONDS.labels(stage=stage).observe(elapsed_seconds)


def record_sale_completed() -> None:
    """Increment the global completed sales counter after a committed checkout."""
    SALES_COMPLETED_TOTAL.inc()


def record_checkout_phase_duration(phase: str, elapsed_seconds: float) -> None:
    """Observe one approved checkout phase while preventing label cardinality leaks."""
    if phase not in CHECKOUT_PHASES:
        raise ValueError(f"Fase de checkout inválida: {phase}")
    CHECKOUT_PHASE_DURATION_SECONDS.labels(phase=phase).observe(elapsed_seconds)


def record_checkout_auth_duration(elapsed_seconds: float) -> None:
    """Observe authentication timing for POS checkout without any dynamic label."""
    CHECKOUT_AUTH_DURATION_SECONDS.observe(elapsed_seconds)


def record_checkout_pre_auth_duration(elapsed_seconds: float) -> None:
    """Observe preparation and possible waits before canonical checkout authentication."""
    CHECKOUT_PRE_AUTH_DURATION_SECONDS.observe(elapsed_seconds)


def checkout_metric_snapshot(metrics: str) -> CheckoutMetricSnapshot:
    """Parse checkout histogram counters from a Prometheus exposition payload."""
    auth_buckets: dict[float, float] = {}
    pre_auth_buckets: dict[float, float] = {}
    phase_buckets: dict[str, dict[float, float]] = {}
    auth_db_buckets: dict[str, dict[float, float]] = {}
    for line in metrics.splitlines():
        match = _HISTOGRAM_BUCKET_PATTERN.match(line)
        if not match:
            continue
        labels = dict(
            label.split("=", 1) for label in (match["labels"] or "").split(",") if label
        )
        upper_bound = labels.get("le", "").strip('"')
        if not upper_bound:
            continue
        bucket = math.inf if upper_bound == "+Inf" else float(upper_bound)
        count = float(match["count"])
        if match["name"] == "checkout_auth_db_duration_seconds":
            stage = labels.get("stage", "").strip('"')
            if stage in CHECKOUT_AUTH_DB_STAGES:
                auth_db_buckets.setdefault(stage, {})[bucket] = count
            continue
        if match["name"] == "checkout_pre_auth_duration_seconds":
            pre_auth_buckets[bucket] = count
            continue
        if match["name"] == "checkout_auth_duration_seconds":
            auth_buckets[bucket] = count
            continue
        phase = labels.get("phase", "").strip('"')
        if phase in CHECKOUT_PHASES:
            phase_buckets.setdefault(phase, {})[bucket] = count
    return CheckoutMetricSnapshot(
        auth_buckets=auth_buckets, phase_buckets=phase_buckets,
        pre_auth_buckets=pre_auth_buckets,
        auth_db_buckets=auth_db_buckets,
    )


def _subtract_buckets(
    before: dict[float, float], after: dict[float, float], context: str
) -> dict[float, float]:
    delta: dict[float, float] = {}
    for bucket, after_count in after.items():
        result = after_count - before.get(bucket, 0.0)
        if result < 0:
            raise ValueError(f"El contador retrocedió para {context} en bucket {bucket}.")
        delta[bucket] = result
    return delta


def checkout_metric_delta(
    before: CheckoutMetricSnapshot, after: CheckoutMetricSnapshot
) -> CheckoutMetricSnapshot:
    """Return per-run histogram counts, rejecting a restarted or inconsistent server."""
    phases = {
        phase: _subtract_buckets(
            before.phase_buckets.get(phase, {}), after_buckets, f"fase {phase}"
        )
        for phase, after_buckets in after.phase_buckets.items()
    }
    return CheckoutMetricSnapshot(
        auth_buckets=_subtract_buckets(before.auth_buckets, after.auth_buckets, "auth"),
        phase_buckets=phases,
        auth_db_buckets={
            stage: _subtract_buckets(before.auth_db_buckets.get(stage, {}), buckets, stage)
            for stage, buckets in after.auth_db_buckets.items()
        },
        pre_auth_buckets=_subtract_buckets(
            before.pre_auth_buckets, after.pre_auth_buckets, "pre_auth"
        ),
    )


def render_prometheus_metrics() -> tuple[bytes, str]:
    """Serialize the application Prometheus registry in text exposition format."""
    return generate_latest(METRICS_REGISTRY), CONTENT_TYPE_LATEST


class PrometheusMetricsMiddleware(BaseHTTPMiddleware):
    """Record HTTP request counts and latency histograms using templated routes only."""

    async def dispatch(self, request: Request, call_next) -> Response:
        method = request.method
        start = time.perf_counter()
        request.scope[HTTP_REQUEST_STARTED_AT] = start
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
