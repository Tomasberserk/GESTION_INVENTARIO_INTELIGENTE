"""Unit contracts for finite checkout-phase telemetry."""

import inspect
import re

import pytest

from app.platform.metrics import (
    record_checkout_phase_duration,
    render_prometheus_metrics,
)
from app.pos_ventas.internal.service import execute_checkout


def test_checkout_phase_metrics_are_finite_private_and_commit_follows_db_commit() -> None:
    """Phase telemetry exposes fixed labels and is emitted only after db.commit()."""
    for phase in ("tenancy", "sale_initialize", "stock_lock", "commit"):
        record_checkout_phase_duration(phase, 0.01)

    with pytest.raises(ValueError, match="Fase de checkout inválida"):
        record_checkout_phase_duration("empresa-privada", 0.01)

    metrics, _ = render_prometheus_metrics()
    metrics_text = metrics.decode("utf-8")
    phases = set(
        re.findall(
            r'checkout_phase_duration_seconds_count\{phase="([^"]+)"\}',
            metrics_text,
        )
    )
    assert phases == {"tenancy", "sale_initialize", "stock_lock", "commit"}
    assert "empresa-privada" not in metrics_text

    checkout_source = inspect.getsource(execute_checkout)
    commit_metric = re.search(
        r'record_checkout_phase_duration\(\s*"commit"', checkout_source
    )
    assert commit_metric is not None
    assert checkout_source.index("db.commit()") < commit_metric.start()
