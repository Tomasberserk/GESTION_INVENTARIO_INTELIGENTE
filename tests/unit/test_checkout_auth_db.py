"""Real SQL event coverage for the opt-in authentication diagnostic."""
import math

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.platform.metrics import checkout_metric_snapshot, render_prometheus_metrics


def snapshot():
    return checkout_metric_snapshot(render_prometheus_metrics()[0].decode())


def test_auth_db_observation_counts_only_its_sql_and_cleans_context(monkeypatch):
    from app.platform.auth_diagnostics import observe_auth_database

    monkeypatch.setenv("CHECKOUT_AUTH_DIAGNOSTICS", "true")
    engine = create_engine("sqlite://")
    before = snapshot()
    with Session(engine) as db:
        with observe_auth_database(db, enabled=True) as observation:
            db.execute(text("select 1"))
            db.execute(text("select 2"))
            assert observation.sql_queries == 2
            assert observation.sql_seconds >= 0
        after = snapshot()
        db.execute(text("select 3"))
        assert snapshot() == after
    engine.dispose()
    for stage in ("connection_acquire", "sql_execute_total"):
        assert after.auth_db_buckets[stage][math.inf] == before.auth_db_buckets.get(stage, {}).get(math.inf, 0) + 1


def test_failed_sql_is_measured_without_leaking_into_next_request(monkeypatch):
    from app.platform.auth_diagnostics import observe_auth_database

    monkeypatch.setenv("CHECKOUT_AUTH_DIAGNOSTICS", "true")
    engine = create_engine("sqlite://")
    with Session(engine) as db:
        with pytest.raises(OperationalError), observe_auth_database(db, enabled=True) as failed:
            db.execute(text("select * from nonexistent_sensitive_table"))
        assert failed.sql_queries == 1
        with observe_auth_database(db, enabled=True) as clean:
            db.execute(text("select 1"))
        assert clean.sql_queries == 1
    assert "nonexistent_sensitive_table" not in render_prometheus_metrics()[0].decode()
    engine.dispose()


def test_disabled_diagnostic_does_not_eagerly_acquire_connection(monkeypatch):
    from app.platform.auth_diagnostics import observe_auth_database

    class ForbiddenConnection:
        def connection(self):
            raise AssertionError("disabled diagnostics must not acquire a connection")

    monkeypatch.delenv("CHECKOUT_AUTH_DIAGNOSTICS", raising=False)
    with observe_auth_database(ForbiddenConnection(), enabled=True) as observation:
        assert observation is None
    monkeypatch.setenv("CHECKOUT_AUTH_DIAGNOSTICS", "true")
    with observe_auth_database(ForbiddenConnection(), enabled=False) as observation:
        assert observation is None
