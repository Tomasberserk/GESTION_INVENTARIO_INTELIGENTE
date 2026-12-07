"""Opt-in authentication DB timing; never records SQL text, parameters or identity."""
import os
import time
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass

from sqlalchemy import event
from sqlalchemy.engine import Engine

from app.platform.metrics import record_checkout_auth_db_duration


@dataclass
class AuthDbObservation:
    sql_seconds: float = 0.0
    sql_queries: int = 0


_CURRENT: ContextVar[AuthDbObservation | None] = ContextVar("checkout_auth_db", default=None)


@event.listens_for(Engine, "before_cursor_execute")
def _start_sql(conn, cursor, statement, parameters, context, executemany):
    observation = _CURRENT.get()
    if observation is not None:
        context._checkout_auth_timer = (observation, time.perf_counter())


def _finish_sql(context):
    timer = getattr(context, "_checkout_auth_timer", None)
    if timer is not None:
        context._checkout_auth_timer = None
        observation, started = timer
        observation.sql_seconds += time.perf_counter() - started
        observation.sql_queries += 1


@event.listens_for(Engine, "after_cursor_execute")
def _end_sql(conn, cursor, statement, parameters, context, executemany):
    _finish_sql(context)


@event.listens_for(Engine, "handle_error")
def _failed_sql(exception_context):
    _finish_sql(exception_context.execution_context)


@contextmanager
def auth_db_stage(stage: str):
    """Time a fixed stage only within an enabled diagnostic context."""
    active = _CURRENT.get() is not None
    started = time.perf_counter() if active else None
    try:
        yield
    finally:
        if started is not None:
            record_checkout_auth_db_duration(stage, time.perf_counter() - started)


@contextmanager
def observe_auth_database(db, *, enabled: bool):
    """Acquire the existing session connection and observe only auth-local SQL.

    Acquisition includes pool wait, connection establishment/ping and transaction
    preparation; cursor execution includes driver/network time, not server CPU only.
    """
    if not enabled or os.getenv("CHECKOUT_AUTH_DIAGNOSTICS", "false").lower() != "true":
        yield None
        return
    observation = AuthDbObservation()
    token = _CURRENT.set(observation)
    try:
        with auth_db_stage("connection_acquire"):
            db.connection()
        yield observation
    finally:
        _CURRENT.reset(token)
        record_checkout_auth_db_duration("sql_execute_total", observation.sql_seconds)
