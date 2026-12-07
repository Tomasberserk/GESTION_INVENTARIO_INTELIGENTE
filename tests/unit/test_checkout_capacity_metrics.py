"""Contracts for S4-6D checkout capacity telemetry."""

import math

import pytest

from app.dependencies import is_checkout_post_route
from app.platform.metrics import (
    checkout_metric_delta,
    checkout_metric_snapshot,
    record_checkout_auth_duration,
    render_prometheus_metrics,
)


def test_checkout_auth_metric_is_unlabelled_and_route_predicate_is_strict() -> None:
    """Only the canonical POS POST route may add authentication timing."""
    before, _ = render_prometheus_metrics()
    before_count = checkout_metric_snapshot(before.decode("utf-8")).auth_buckets[math.inf]
    record_checkout_auth_duration(0.01)

    metrics, _ = render_prometheus_metrics()
    metrics_text = metrics.decode("utf-8")
    assert checkout_metric_snapshot(metrics_text).auth_buckets[math.inf] == before_count + 1
    assert 'checkout_auth_duration_seconds_count{' not in metrics_text

    assert is_checkout_post_route("POST", "/api/v1/ventas/{empresa_id}") is True
    assert is_checkout_post_route("GET", "/api/v1/ventas/{empresa_id}") is False
    assert is_checkout_post_route("POST", "/api/v1/productos") is False


def test_checkout_metric_delta_uses_per_run_bucket_differences() -> None:
    """Cumulative Prometheus counters must be subtracted before a profile p95."""
    before = checkout_metric_snapshot(
        '\n'.join(
            [
                'checkout_auth_duration_seconds_bucket{le="0.1"} 4',
                'checkout_auth_duration_seconds_bucket{le="0.3"} 8',
                'checkout_phase_duration_seconds_bucket{phase="tenancy",le="0.1"} 3',
                'checkout_phase_duration_seconds_bucket{phase="tenancy",le="0.3"} 8',
            ]
        )
    )
    after = checkout_metric_snapshot(
        '\n'.join(
            [
                'checkout_auth_duration_seconds_bucket{le="0.1"} 9',
                'checkout_auth_duration_seconds_bucket{le="0.3"} 12',
                'checkout_phase_duration_seconds_bucket{phase="tenancy",le="0.1"} 7',
                'checkout_phase_duration_seconds_bucket{phase="tenancy",le="0.3"} 12',
            ]
        )
    )

    delta = checkout_metric_delta(before, after)

    assert delta.auth_buckets == {0.1: 5.0, 0.3: 4.0}
    assert delta.phase_buckets == {"tenancy": {0.1: 4.0, 0.3: 4.0}}


def test_checkout_metric_delta_rejects_counter_regression() -> None:
    """A server restart or malformed snapshot cannot be interpreted as latency."""
    before = checkout_metric_snapshot('checkout_auth_duration_seconds_bucket{le="0.1"} 2')
    after = checkout_metric_snapshot('checkout_auth_duration_seconds_bucket{le="0.1"} 1')

    with pytest.raises(ValueError, match="retrocedió"):
        checkout_metric_delta(before, after)


def test_checkout_metric_delta_preserves_infinite_bucket_as_unbounded_p95() -> None:
    """A saturated final bucket must remain unknown instead of being capped at 10s."""
    before = checkout_metric_snapshot(
        '\n'.join(
            [
                'checkout_auth_duration_seconds_bucket{le="10.0"} 0',
                'checkout_auth_duration_seconds_bucket{le="+Inf"} 0',
            ]
        )
    )
    after = checkout_metric_snapshot(
        '\n'.join(
            [
                'checkout_auth_duration_seconds_bucket{le="10.0"} 0',
                'checkout_auth_duration_seconds_bucket{le="+Inf"} 2',
            ]
        )
    )

    delta = checkout_metric_delta(before, after)

    from scripts.run_s4_6_capacity_profile import p95_bucket_bound_ms

    assert delta.auth_buckets == {10.0: 0.0, math.inf: 2.0}
    assert p95_bucket_bound_ms(delta.auth_buckets) is None
