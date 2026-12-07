"""Safety contracts for the S4-6D local checkout capacity profiler."""

from argparse import Namespace
from pathlib import Path

import pytest
import yaml

from scripts.run_s4_6_capacity_profile import (
    PROFILE_USERS,
    PROFILE_WORKERS,
    terminate_owned_process,
    validate_profile_matrix,
)
from scripts.run_s4_6_locust import validate_nfr01_users


class _OwnedProcess:
    """Minimal controllable process double for owned-child cleanup behavior."""

    def __init__(self) -> None:
        self.terminated = False
        self.waited = False

    def poll(self) -> None:
        return None

    def terminate(self) -> None:
        self.terminated = True

    def wait(self, timeout: float) -> None:
        assert timeout == 10
        self.waited = True


def test_profile_accepts_only_the_approved_capacity_matrix() -> None:
    """An accidental expensive or misleading load matrix must stop before launch."""
    assert PROFILE_USERS == (1, 10, 25, 50)
    assert PROFILE_WORKERS == (1, 2)
    validate_profile_matrix(PROFILE_USERS, PROFILE_WORKERS)

    with pytest.raises(ValueError, match="usuarios"):
        validate_profile_matrix((1, 5, 50), PROFILE_WORKERS)
    with pytest.raises(ValueError, match="workers"):
        validate_profile_matrix(PROFILE_USERS, (1, 3))


def test_profile_terminates_only_its_owned_child_process() -> None:
    """Cleanup receives a concrete child object, never a name or global process list."""
    process = _OwnedProcess()

    terminate_owned_process(process)

    assert process.terminated is True
    assert process.waited is True


def test_canonical_nfr01_runner_still_rejects_non_fifty_user_runs() -> None:
    """Diagnostic levels cannot silently replace the official 50-user benchmark."""
    validate_nfr01_users(50)

    with pytest.raises(ValueError, match="exactamente 50"):
        validate_nfr01_users(25)


def test_profile_evidence_path_never_contains_fixture_or_token_material(tmp_path: Path) -> None:
    """The diagnostic artefacts may contain timings but never fixture JSON paths."""
    from scripts.run_s4_6_capacity_profile import profile_evidence_paths

    csv_path, markdown_path = profile_evidence_paths(tmp_path, "20261206T000000Z")

    assert csv_path.name == "s4-6d-checkout-capacity-20261206T000000Z.csv"
    assert markdown_path.name == "s4-6d-checkout-capacity-20261206T000000Z.md"
    assert "fixture" not in str(csv_path).lower()
    assert "token" not in str(markdown_path).lower()


def test_profile_row_uses_locust_and_delta_metrics_without_credentials(tmp_path: Path) -> None:
    """Each row must describe one measured level, not cumulative server history."""
    from scripts.run_s4_6_capacity_profile import (
        build_profile_row,
        profile_evidence_paths,
        write_profile_evidence,
    )

    stats_path = tmp_path / "level_stats.csv"
    stats_path.write_text(
        "Type,Name,Request Count,Failure Count,Requests/s,50%,95%\n"
        "POST,/api/v1/ventas/:empresa_id,8,0,4.0,125,300\n",
        encoding="utf-8",
    )
    before = "\n".join(
        [
            'checkout_pre_auth_duration_seconds_bucket{le="0.5"} 4',
            'checkout_auth_duration_seconds_bucket{le="0.1"} 4',
            'checkout_auth_duration_seconds_bucket{le="0.3"} 4',
            *[
                f'checkout_phase_duration_seconds_bucket{{phase="{phase}",le="0.1"}} 4'
                for phase in ("tenancy", "sale_initialize", "stock_lock", "commit")
            ],
        ]
    )
    after = "\n".join(
        [
            'checkout_pre_auth_duration_seconds_bucket{le="0.5"} 12',
            'checkout_auth_duration_seconds_bucket{le="0.1"} 12',
            'checkout_auth_duration_seconds_bucket{le="0.3"} 12',
            *[
                f'checkout_phase_duration_seconds_bucket{{phase="{phase}",le="0.1"}} 12'
                for phase in ("tenancy", "sale_initialize", "stock_lock", "commit")
            ],
        ]
    )

    row = build_profile_row(
        workers=2,
        users=50,
        stats_path=stats_path,
        metrics_before=before,
        metrics_after=after,
    )

    assert row["workers"] == 2
    assert row["users"] == 50
    assert row["requests"] == 8
    assert row["p50_ms"] == 125.0
    assert row["p95_ms"] == 300.0
    assert row["nfr01_status"] == "FAIL"
    assert row["auth_p95_bound_ms"] == 100.0
    assert row["pre_auth_p95_bound_ms"] == 500.0
    assert row["commit_p95_bound_ms"] == 100.0

    _, markdown_path = profile_evidence_paths(tmp_path, "20261206T000000Z")
    write_profile_evidence([row], markdown_path)
    markdown = markdown_path.read_text(encoding="utf-8")
    assert "300.0" in markdown
    assert "FAIL" in markdown
    assert "token" not in markdown.lower()
    assert ".json" not in markdown.lower()


def test_multiworker_row_leaves_in_memory_phase_metrics_unavailable(tmp_path: Path) -> None:
    """A single /metrics scrape cannot aggregate independent Uvicorn worker registries."""
    from scripts.run_s4_6_capacity_profile import build_profile_row

    stats_path = tmp_path / "level_stats.csv"
    stats_path.write_text(
        "Type,Name,Request Count,Failure Count,Requests/s,50%,95%\n"
        "POST,/api/v1/ventas/:empresa_id,8,0,4.0,125,250\n",
        encoding="utf-8",
    )

    row = build_profile_row(
        workers=2,
        users=50,
        stats_path=stats_path,
        metrics_before=None,
        metrics_after=None,
    )

    assert row["p95_ms"] == 250.0
    assert row["auth_p95_bound_ms"] is None
    assert row["commit_p95_bound_ms"] is None
    assert row["nfr01_status"] == "PASS"

    markdown_path = tmp_path / "matrix.md"
    from scripts.run_s4_6_capacity_profile import write_profile_evidence

    write_profile_evidence([row], markdown_path)
    assert "| N/D | N/D |" in markdown_path.read_text(encoding="utf-8")


def test_profile_matrix_owns_only_its_children_and_deletes_every_fixture(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The complete diagnostic orchestration remains local, finite and self-cleaning."""
    import json

    import scripts.run_s4_6_capacity_profile as profile

    events: list[tuple[str, object]] = []
    processes: list[_OwnedProcess] = []
    fixture_counter = iter(range(1, 20))
    metric_count = 0

    def metric_text():
        groups = [('checkout_auth_duration_seconds', ''), ('checkout_pre_auth_duration_seconds', '')]
        groups += [('checkout_phase_duration_seconds', f'phase="{phase}",') for phase in profile.CHECKOUT_PHASES]
        groups += [('checkout_auth_db_duration_seconds', f'stage="{stage}",') for stage in profile.CHECKOUT_AUTH_DB_STAGES]
        return '\n'.join(f'{name}_bucket{{{labels}le="{bound}"}} {metric_count}'
                         for name, labels in groups for bound in ("0.1", "+Inf"))

    monkeypatch.setattr(profile, "run_migrations", lambda url: events.append(("migrate", url)))
    monkeypatch.setattr(profile, "reserve_local_port", lambda: 8123)

    def launch(
        port: int, workers: int, database_url: str, docker_internal: bool = False
    ) -> _OwnedProcess:
        del port, database_url, docker_internal
        process = _OwnedProcess()
        processes.append(process)
        events.append(("launch", workers))
        return process

    monkeypatch.setattr(profile, "launch_local_uvicorn", launch)
    monkeypatch.setattr(profile, "wait_for_live_health", lambda target: events.append(("live", target)))
    monkeypatch.setattr(profile, "fetch_prometheus_metrics", lambda target: metric_text())

    def fixture_path() -> Path:
        return tmp_path / f"fixture-{next(fixture_counter)}.json"

    monkeypatch.setattr(profile, "checkout_fixture_path", fixture_path)
    monkeypatch.setattr(
        profile,
        "create_checkout_fixtures",
        lambda target, users, path: path.write_text("synthetic-jwt", encoding="utf-8"),
    )

    def run_locust(target: str, users: int, fixture: Path, prefix: Path, spawn_rate: int, run_time: str) -> None:
        nonlocal metric_count
        del target, fixture, spawn_rate, run_time
        metric_count += users
        prefix.with_name(f"{prefix.name}-final.json").write_text(json.dumps({
            "started": users, "finished": users, "requests": users, "failures": 0,
            "rps": 1, "p50_ms": 10, "p95_ms": 20, "drain_seconds": 0.1,
            "requested_seconds": 30, "active_seconds": 30, "normal_stop": True,
        }))
        prefix.with_name(f"{prefix.name}_stats.csv").write_text(
            "Type,Name,Request Count,Failure Count,Requests/s,50%,95%\n"
            f"POST,/api/v1/ventas/:empresa_id,{users},0,1.0,10,20\n",
            encoding="utf-8",
        )

    monkeypatch.setattr(profile, "run_locust_checkout", run_locust)

    evidence = profile.run_profile_matrix(
        database_url="postgresql://localhost/gestion_s4_6_test",
        evidence_dir=tmp_path,
        run_time="1s",
        spawn_rate=10,
        stamp="20261206T000000Z",
    )

    assert evidence.exists()
    assert events[0] == ("migrate", "postgresql://localhost/gestion_s4_6_test")
    assert [event for event in events if event[0] == "launch"] == [
        ("launch", 1),
        ("launch", 2),
    ]
    assert all(process.terminated and process.waited for process in processes)
    assert list(tmp_path.glob("fixture-*.json")) == []
    snapshots = list(tmp_path.glob("*-metrics-*.prom"))
    assert len(snapshots) == 8  # before/after for four single-worker levels only
    assert all("-w1-" in path.name for path in snapshots)


def test_profile_cli_routes_explicit_test_inputs_to_the_matrix(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The executable entry point exposes no implicit database or remote target."""
    import scripts.run_s4_6_capacity_profile as profile

    evidence = tmp_path / "s4-6d-checkout-capacity-20261206T000000Z.md"
    monkeypatch.setattr(
        profile,
        "parse_args",
        lambda: Namespace(
            database_url="postgresql://localhost/gestion_s4_6_test",
            evidence_dir=tmp_path,
            run_time="3s",
            spawn_rate=4,
            docker_internal=False,
        ),
    )
    observed: dict[str, object] = {}

    def run_matrix(**kwargs: object) -> Path:
        observed.update(kwargs)
        return evidence

    monkeypatch.setattr(profile, "run_profile_matrix", run_matrix)

    assert profile.main() == 0
    assert observed["database_url"] == "postgresql://localhost/gestion_s4_6_test"
    assert observed["run_time"] == "3s"
    assert str(evidence) in capsys.readouterr().out


def test_docker_internal_database_host_requires_explicit_flag() -> None:
    """Only the fixed Compose service is eligible for the opt-in Docker path."""
    from scripts.run_s4_6_locust import validate_test_database_url

    docker_url = "postgresql://s4_6_runner:test@s4_6_postgres:5432/gestion_s4_6_test"
    with pytest.raises(ValueError, match="PostgreSQL local"):
        validate_test_database_url(docker_url)

    assert (
        validate_test_database_url(docker_url, allow_docker_internal=True) == docker_url
    )
    with pytest.raises(ValueError, match="s4_6_postgres"):
        validate_test_database_url(
            "postgresql://s4_6_runner:test@postgres:5432/gestion_s4_6_test",
            allow_docker_internal=True,
        )
    with pytest.raises(ValueError, match="test, s4_6 o locust"):
        validate_test_database_url(
            "postgresql://s4_6_runner:test@s4_6_postgres:5432/gestion_neiva",
            allow_docker_internal=True,
        )


def test_profile_cli_forwards_docker_internal_flag(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The broader database host is impossible without an explicit CLI choice."""
    import scripts.run_s4_6_capacity_profile as profile

    monkeypatch.setattr(
        profile,
        "parse_args",
        lambda: Namespace(
            database_url="postgresql://s4_6_runner:test@s4_6_postgres/gestion_s4_6_test",
            evidence_dir=tmp_path,
            run_time="3s",
            spawn_rate=4,
            docker_internal=True,
        ),
    )
    observed: dict[str, object] = {}
    monkeypatch.setattr(
        profile,
        "run_profile_matrix",
        lambda **kwargs: observed.update(kwargs) or tmp_path / "evidence.md",
    )

    assert profile.main() == 0
    assert observed["docker_internal"] is True


def test_docker_internal_compose_contract_is_ephemeral_and_private() -> None:
    """The diagnostic topology cannot expose Windows ports or preserve a database."""
    from scripts.run_s4_6_locust import PROJECT_ROOT

    compose_path = PROJECT_ROOT / "docker-compose.s4-6d.yml"
    assert compose_path.exists()
    compose = compose_path.read_text(encoding="utf-8")
    config = yaml.safe_load(compose)
    profile_service = config["services"]["capacity-profile"]

    assert "s4_6_postgres:" in compose
    assert "capacity-profile:" in compose
    assert "image: postgres:16-alpine" in compose
    assert "tmpfs:" in compose
    assert "/var/lib/postgresql/data" in compose
    assert "ports:" not in compose
    assert "env_file" not in profile_service
    assert "./docs/audits/evidence:/app/docs/audits/evidence" in compose
    assert "python" in compose
    assert "-m" in compose
    assert "scripts.run_s4_6_capacity_profile" in compose
    assert "--docker-internal" in compose


def test_docker_internal_profile_has_an_explicit_nonproduction_signing_key() -> None:
    """The isolated profiler must boot without inheriting a developer .env secret."""
    from scripts.run_s4_6_locust import PROJECT_ROOT

    compose_path = PROJECT_ROOT / "docker-compose.s4-6d.yml"
    config = yaml.safe_load(compose_path.read_text(encoding="utf-8"))
    profile_environment = config["services"]["capacity-profile"]["environment"]

    assert profile_environment["SECRET_KEY"] == "s4-6-capacity-profile-not-for-production"


def test_saved_metric_snapshot_recalculates_pre_auth_without_dynamic_data(tmp_path):
    from app.platform.metrics import checkout_metric_delta, checkout_metric_snapshot
    from scripts.run_s4_6_capacity_profile import write_checkout_metric_snapshot

    path = tmp_path / "safe.prom"
    write_checkout_metric_snapshot(path, '\n'.join([
        'checkout_pre_auth_duration_seconds_bucket{le="0.5"} 10',
        'checkout_pre_auth_duration_seconds_bucket{le="+Inf"} 10',
        'checkout_auth_duration_seconds_bucket{le="0.1"} 10',
        'checkout_phase_duration_seconds_bucket{phase="commit",le="0.1"} 10',
        'http_requests_total{route="/sensitive-user"} 1',
        'checkout_phase_duration_seconds_bucket{phase="sensitive-user",le="0.1"} 1',
    ]))
    saved = path.read_text(encoding="utf-8")
    assert "sensitive-user" not in saved
    after = checkout_metric_snapshot(saved)
    before = checkout_metric_snapshot('checkout_pre_auth_duration_seconds_bucket{le="0.5"} 3')
    assert checkout_metric_delta(before, after).pre_auth_buckets[0.5] == 7


def test_final_load_summary_rejects_interrupted_or_failed_requests(tmp_path):
    import json

    from scripts.run_s4_6_capacity_profile import read_final_checkout_stats

    path = tmp_path / "final.json"
    valid = {"started": 4, "finished": 4, "requests": 4, "failures": 0,
             "rps": 2, "p50_ms": 10, "p95_ms": 20, "drain_seconds": 0.2,
             "requested_seconds": 30, "active_seconds": 30, "normal_stop": True}
    path.write_text(json.dumps(valid))
    assert read_final_checkout_stats(path)["Request Count"] == 4
    for broken in ({"finished": 3}, {"requests": 3}, {"failures": 1}, {"started": 0}, {"active_seconds": 10}, {"active_seconds": 60}, {"normal_stop": False}):
        path.write_text(json.dumps({**valid, **broken}))
        with pytest.raises(ValueError, match="incompleta"):
            read_final_checkout_stats(path)


def test_completed_histograms_must_match_final_http_population():
    from app.platform.metrics import checkout_metric_delta, checkout_metric_snapshot
    from scripts.run_s4_6_capacity_profile import validate_completed_observations

    empty = checkout_metric_snapshot("")
    after = checkout_metric_snapshot('\n'.join([
        'checkout_auth_duration_seconds_bucket{le="+Inf"} 4',
        'checkout_pre_auth_duration_seconds_bucket{le="+Inf"} 5',
    ]))
    with pytest.raises(ValueError, match="muestras"):
        validate_completed_observations(checkout_metric_delta(empty, after), 4)


def test_local_profile_enables_diagnostics_in_its_child(monkeypatch):
    import scripts.run_s4_6_capacity_profile as profile

    observed = {}
    monkeypatch.delenv("CHECKOUT_AUTH_DIAGNOSTICS", raising=False)
    monkeypatch.setattr(profile.subprocess, "Popen", lambda *args, **kwargs: observed.update(kwargs))
    profile.launch_local_uvicorn(8123, 1, "postgresql://localhost/gestion_s4_6_test")
    assert observed["env"]["CHECKOUT_AUTH_DIAGNOSTICS"] == "true"


def test_load_clock_excludes_report_rendering_from_drain(tmp_path, monkeypatch):
    import json
    import runpy
    import sys
    from types import SimpleNamespace

    fixtures = tmp_path / "fixtures.json"
    fixtures.write_text(json.dumps([{"token": "synthetic", "empresa_id": "a", "producto_id": "b"}]))
    final = tmp_path / "final.json"
    monkeypatch.setenv("S4_6_LOCUST_FIXTURE", str(fixtures))
    monkeypatch.setenv("S4_6_FINAL_STATS", str(final))
    event = SimpleNamespace(add_listener=lambda fn: fn)
    monkeypatch.setitem(sys.modules, "locust", SimpleNamespace(
        HttpUser=object, between=lambda *args: None, task=lambda fn: fn,
        events=SimpleNamespace(test_start=event, test_stopping=event, test_stop=event, quitting=event),
    ))
    monkeypatch.setitem(sys.modules, "locust.util.timespan", SimpleNamespace(parse_timespan=lambda value: 30))
    namespace = runpy.run_path("tests/stress/locust_checkout_only.py")
    clock = iter([100.0, 130.0, 132.0, 200.0])
    monkeypatch.setattr(namespace["time"], "perf_counter", lambda: next(clock))
    namespace["mark_load_start"](None)
    namespace["mark_drain_start"](None)
    namespace["mark_drain_end"](None)
    namespace["_attempts"].update(started=4, finished=4)
    entry = SimpleNamespace(num_requests=4, num_failures=0, total_rps=1,
                            get_response_time_percentile=lambda percentile: 20)
    environment = SimpleNamespace(runner=SimpleNamespace(state="stopped", stats=SimpleNamespace(get=lambda *args: entry)),
                                  parsed_options=SimpleNamespace(run_time="30s"))
    namespace["save_final_checkout_stats"](environment)
    result = json.loads(final.read_text())
    assert result["active_seconds"] == 30
    assert result["drain_seconds"] == 2
