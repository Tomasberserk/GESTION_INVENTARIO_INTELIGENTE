"""Exercise load-window and in-flight completion without gevent monkey-patching pytest."""
import json
import runpy
import sys
from types import SimpleNamespace

import pytest


@pytest.fixture
def workload(tmp_path, monkeypatch):
    fixtures = tmp_path / "fixtures.json"
    fixtures.write_text(json.dumps([{"token": "test", "empresa_id": "a", "producto_id": "b"}]))
    monkeypatch.setenv("S4_6_LOCUST_FIXTURE", str(fixtures))
    monkeypatch.setenv("S4_6_FINAL_STATS", str(tmp_path / "final.json"))
    event = SimpleNamespace(add_listener=lambda fn: fn)
    monkeypatch.setitem(sys.modules, "locust", SimpleNamespace(
        HttpUser=object, between=lambda *args: None, task=lambda fn: fn,
        events=SimpleNamespace(test_start=event, test_stopping=event, test_stop=event, quitting=event),
    ))
    monkeypatch.setitem(sys.modules, "locust.util.timespan", SimpleNamespace(parse_timespan=lambda value: 30))
    green = SimpleNamespace(sleep=lambda seconds: None, spawn=lambda *args: None)
    monkeypatch.setitem(sys.modules, "gevent", green)
    namespace = runpy.run_path("tests/stress/locust_checkout_only.py")
    return namespace, green


def test_early_scheduler_wakeup_does_not_shorten_load(workload, monkeypatch):
    namespace, green = workload
    now = [100.0]
    monkeypatch.setattr(namespace["time"], "perf_counter", lambda: now[0])
    namespace["mark_load_start"](None)
    sleeps = []

    def early_sleep(seconds):
        sleeps.append(seconds)
        now[0] += min(seconds, 1.0)  # wake early, repeatedly

    green.sleep = early_sleep
    stopped = []
    environment = SimpleNamespace(runner=SimpleNamespace(quit=lambda: stopped.append(now[0])))
    namespace["stop_after_load_window"](environment, 30)
    assert stopped == [130.0]
    assert len(sleeps) > 1


def test_drain_blocks_new_requests_and_waits_for_old_one(workload, monkeypatch):
    namespace, green = workload
    now = [100.0]
    monkeypatch.setattr(namespace["time"], "perf_counter", lambda: now[0])
    namespace["mark_load_start"](None)
    now[0] = 130.0
    namespace["_attempts"].update(started=1, finished=0)
    user = namespace["CheckoutOnlyUser"]()
    calls = []
    user.client = SimpleNamespace(post=lambda *args, **kwargs: calls.append(args))
    user.empresa_id, user.producto_id = "a", "b"

    def complete_inflight(seconds):
        user.registrar_venta()  # no new request is allowed during drain
        now[0] += 2
        namespace["_attempts"]["finished"] = 1

    green.sleep = complete_inflight
    environment = SimpleNamespace(stop_timeout=45)
    namespace["mark_drain_start"](environment)
    namespace["mark_drain_end"](environment)
    assert calls == []
    assert namespace["_attempts"] == {"started": 1, "finished": 1}
    assert environment.stop_timeout == 43


def test_stuck_request_exhausts_single_drain_budget(workload, monkeypatch):
    namespace, green = workload
    now = [100.0]
    monkeypatch.setattr(namespace["time"], "perf_counter", lambda: now[0])
    namespace["mark_load_start"](None)
    now[0] = 130.0
    namespace["_attempts"].update(started=1, finished=0)
    green.sleep = lambda seconds: now.__setitem__(0, now[0] + 1)
    environment = SimpleNamespace(stop_timeout=45)
    namespace["mark_drain_start"](environment)
    assert now[0] == 175.0
    assert environment.stop_timeout == 0
    assert namespace["_attempts"] == {"started": 1, "finished": 0}


def test_profile_uses_own_clock_instead_of_competing_cli_timer(tmp_path, monkeypatch):
    import scripts.run_s4_6_capacity_profile as profile

    observed = {}
    monkeypatch.setattr(profile.subprocess, "run", lambda args, **kwargs: observed.update(args=args, **kwargs))
    profile.run_locust_checkout("http://127.0.0.1:8123", 10, tmp_path / "fixture", tmp_path / "result", 10, "30s")
    assert "--run-time" not in observed["args"]
    assert observed["env"]["S4_6_PROFILE_RUN_TIME"] == "30s"


@pytest.mark.parametrize("run_time", ["", "abc", "0", "0s", "-1s"])
def test_bad_duration_cannot_start_database_or_load(tmp_path, monkeypatch, run_time):
    import scripts.run_s4_6_capacity_profile as profile

    def forbidden(*args):
        raise AssertionError("invalid duration reached database mutation")

    monkeypatch.setattr(profile, "run_migrations", forbidden)
    with pytest.raises(ValueError, match="duración"):
        profile.run_profile_matrix(database_url="postgresql://localhost/gestion_s4_6_test",
                                   evidence_dir=tmp_path, run_time=run_time, spawn_rate=10)


def test_subprocess_has_finite_watchdog(tmp_path, monkeypatch):
    import scripts.run_s4_6_capacity_profile as profile

    observed = {}
    monkeypatch.setattr(profile.subprocess, "run", lambda args, **kwargs: observed.update(kwargs))
    profile.run_locust_checkout("http://127.0.0.1:8123", 1, tmp_path / "fixture", tmp_path / "result", 1, "1m")
    assert observed["env"]["S4_6_PROFILE_RUN_TIME"] == "60s"
    assert observed["timeout"] == 60 + 45 + 120


def test_reentrant_stop_does_not_restart_drain_budget(workload, monkeypatch):
    namespace, green = workload
    now = [100.0]
    monkeypatch.setattr(namespace["time"], "perf_counter", lambda: now[0])
    namespace["mark_load_start"](None)
    now[0] = 130.0
    namespace["_attempts"].update(started=1, finished=0)
    environment = SimpleNamespace(stop_timeout=45)
    reentered = []

    def tick(seconds):
        now[0] += 1
        if not reentered:
            reentered.append(True)
            namespace["mark_drain_start"](environment)

    green.sleep = tick
    namespace["mark_drain_start"](environment)
    assert now[0] == 175.0
    assert environment.stop_timeout == 0
