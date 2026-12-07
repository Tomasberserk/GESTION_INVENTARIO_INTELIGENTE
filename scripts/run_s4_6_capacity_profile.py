"""Run the protected local-only S4-6D checkout capacity profile.

This is diagnostic infrastructure, not a production load-test launcher. It
accepts only the approved matrix, local hosts and test-named PostgreSQL URLs.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import re
import socket
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol
from urllib.request import urlopen

from app.platform.metrics import (
    CHECKOUT_AUTH_DB_STAGES,
    CheckoutMetricSnapshot,
    checkout_metric_delta,
    checkout_metric_snapshot,
)
from scripts.run_s4_6_locust import (
    CHECKOUT_PHASES,
    PROJECT_ROOT,
    checkout_fixture_path,
    cleanup_fixture_file,
    create_checkout_fixtures,
    fetch_prometheus_metrics,
    locate_stats_row,
    run_migrations,
    validate_local_http_target,
    validate_test_database_url,
)

PROFILE_USERS = (1, 10, 25, 50)
PROFILE_WORKERS = (1, 2)


def profile_duration_seconds(value: str) -> int:
    """Validate before any mutation, without importing Locust/gevent in this process."""
    if value.isascii() and value.isdigit():
        seconds = int(value)
    else:
        match = re.fullmatch(r"(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s)?", value, re.ASCII)
        if not match or not value:
            raise ValueError("La duración debe ser positiva, por ejemplo 30s o 1m.")
        seconds = sum(int(part or 0) * unit for part, unit in zip(match.groups(), (3600, 60, 1), strict=True))
    if seconds <= 0:
        raise ValueError("La duración debe ser positiva.")
    return seconds


class OwnedProcess(Protocol):
    """Minimum lifecycle contract for a child process launched by this runner."""

    def poll(self) -> int | None: ...

    def terminate(self) -> None: ...

    def kill(self) -> None: ...

    def wait(self, timeout: float) -> int: ...


def validate_profile_matrix(users: tuple[int, ...], workers: tuple[int, ...]) -> None:
    """Reject capacity shapes that are not the approved S4-6D experiment."""
    if users != PROFILE_USERS:
        raise ValueError(f"La matriz de usuarios debe ser exactamente {PROFILE_USERS}.")
    if workers != PROFILE_WORKERS:
        raise ValueError(f"La matriz de workers debe ser exactamente {PROFILE_WORKERS}.")


def profile_evidence_paths(evidence_dir: Path, stamp: str) -> tuple[Path, Path]:
    """Return credential-free diagnostic evidence destinations."""
    prefix = evidence_dir / f"s4-6d-checkout-capacity-{stamp}"
    return prefix.with_suffix(".csv"), prefix.with_suffix(".md")


def reserve_local_port() -> int:
    """Ask the OS for a currently available loopback port before launching Uvicorn."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        return int(listener.getsockname()[1])


def launch_local_uvicorn(
    port: int, workers: int, database_url: str, docker_internal: bool = False
) -> subprocess.Popen[str]:
    """Launch a local test API and return its concrete child-process handle."""
    validate_test_database_url(database_url, allow_docker_internal=docker_internal)
    if workers not in PROFILE_WORKERS:
        raise ValueError(f"Workers permitidos: {PROFILE_WORKERS}.")
    if not 1024 <= port <= 65535:
        raise ValueError("El puerto local debe estar entre 1024 y 65535.")
    environment = {
        **os.environ,
        "DATABASE_URL": database_url,
        "ENVIRONMENT": "test",
        "METRICS_ENABLED": "true",
        "CHECKOUT_AUTH_DIAGNOSTICS": "true",
    }
    return subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--workers",
            str(workers),
        ],
        cwd=PROJECT_ROOT,
        env=environment,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.STDOUT,
        text=True,
    )


def wait_for_live_health(target: str, timeout_seconds: float = 30.0) -> None:
    """Wait for the child API's cheap liveness endpoint without using remote hosts."""
    target = validate_local_http_target(target)
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        try:
            with urlopen(f"{target}/health/live", timeout=1.0) as response:  # noqa: S310
                if response.status == 200:
                    return
        except OSError:
            time.sleep(0.2)
    raise RuntimeError("La API local no alcanzó /health/live dentro del tiempo permitido.")


def terminate_owned_process(process: OwnedProcess) -> None:
    """Stop exactly the supplied child process, never a process found by name."""
    if process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=10)


def p95_bucket_bound_ms(buckets: dict[float, float]) -> float | None:
    """Return the smallest finite histogram bucket containing 95 percent of a run."""
    if not buckets:
        return None
    ordered = sorted(buckets.items())
    total = ordered[-1][1]
    if total <= 0:
        return None
    for upper_bound, count in ordered:
        if count >= total * 0.95:
            if math.isinf(upper_bound):
                return None
            return upper_bound * 1000
    return None


def build_profile_row(
    *,
    workers: int,
    users: int,
    stats_path: Path,
    metrics_before: str | None,
    metrics_after: str | None,
    final_stats: dict | None = None,
) -> dict[str, int | float | str | None]:
    """Build one credential-free capacity row from Locust and per-run metric deltas."""
    if workers not in PROFILE_WORKERS or users not in PROFILE_USERS:
        raise ValueError("La fila debe pertenecer a la matriz S4-6D aprobada.")
    checkout = final_stats if final_stats is not None else locate_stats_row(stats_path, "POST", "/api/v1/ventas/:empresa_id")
    auth_p95_bound_ms: float | None = None
    pre_auth_p95_bound_ms: float | None = None
    auth_db_bounds = {f"{stage}_p95_bound_ms": None for stage in CHECKOUT_AUTH_DB_STAGES}
    phase_bounds: dict[str, float | None] = {
        f"{phase}_p95_bound_ms": None for phase in sorted(CHECKOUT_PHASES)
    }
    if metrics_before is not None and metrics_after is not None:
        metric_delta = checkout_metric_delta(
            checkout_metric_snapshot(metrics_before), checkout_metric_snapshot(metrics_after)
        )
        auth_p95_bound_ms = p95_bucket_bound_ms(metric_delta.auth_buckets)
        pre_auth_p95_bound_ms = p95_bucket_bound_ms(metric_delta.pre_auth_buckets)
        auth_db_bounds = {
            f"{stage}_p95_bound_ms": p95_bucket_bound_ms(metric_delta.auth_db_buckets.get(stage, {}))
            for stage in CHECKOUT_AUTH_DB_STAGES
        }
        if final_stats is not None:
            validate_completed_observations(metric_delta, int(checkout["Request Count"]))
        phase_bounds = {
            f"{phase}_p95_bound_ms": p95_bucket_bound_ms(
                metric_delta.phase_buckets.get(phase, {})
            )
            for phase in sorted(CHECKOUT_PHASES)
        }
    p95_ms = float(checkout["95%"])
    failures = int(float(checkout["Failure Count"]))
    status = "N/A"
    if users == 50:
        status = "PASS" if p95_ms < 300 and failures == 0 else "FAIL"
    return {
        "workers": workers,
        "users": users,
        "requests": int(float(checkout["Request Count"])),
        "failures": failures,
        "rps": float(checkout["Requests/s"]),
        "p50_ms": float(checkout["50%"]),
        "p95_ms": p95_ms,
        "pre_auth_p95_bound_ms": pre_auth_p95_bound_ms,
        "auth_p95_bound_ms": auth_p95_bound_ms,
        **phase_bounds,
        **auth_db_bounds,
        "drain_seconds": checkout.get("drain_seconds"),
        "requested_seconds": checkout.get("requested_seconds"),
        "active_seconds": checkout.get("active_seconds"),
        "nfr01_status": status,
    }


EVIDENCE_COLUMNS = (
    "workers",
    "users",
    "requests",
    "failures",
    "rps",
    "p50_ms",
    "p95_ms",
    "pre_auth_p95_bound_ms",
    "auth_p95_bound_ms",
    "tenancy_p95_bound_ms",
    "sale_initialize_p95_bound_ms",
    "stock_lock_p95_bound_ms",
    "commit_p95_bound_ms",
    "connection_acquire_p95_bound_ms",
    "user_lookup_p95_bound_ms",
    "company_check_p95_bound_ms",
    "sql_execute_total_p95_bound_ms",
    "requested_seconds",
    "active_seconds",
    "drain_seconds",
    "nfr01_status",
)


def write_profile_evidence(
    rows: list[dict[str, int | float | str | None]], markdown_path: Path
) -> Path:
    """Write a CSV and Markdown matrix containing only measured timing values."""
    markdown_path.parent.mkdir(parents=True, exist_ok=True)
    csv_path = markdown_path.with_suffix(".csv")
    with csv_path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=EVIDENCE_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)

    lines = [
        "# Evidencia S4-6D — perfil de capacidad checkout",
        "",
        "- Alcance: carga sintética local; no se usaron datos reales ni se conservaron fixtures.",
        "- Las fases son cotas superiores p95 de histogramas delta, no percentiles exactos.",
        "- NFR-01 se evalúa únicamente en filas de 50 usuarios y exige p95 estrictamente menor a 300 ms.",
        "",
        "- Pre-auth mide desde entrada al middleware hasta autenticación: preparación y posibles esperas, no una cola aislada.",
        "- Histogramas de un worker: snapshots filtrados antes/después en archivos .prom; dos workers: N/D por registros independientes.",
        "- Las cotas p95 no se suman ni restan. HTTP usa el resumen final JSON; CSV periódicos se conservan como fuente histórica.",
        "- Locust espera hasta 45 s a tareas pendientes; el resumen exige iniciadas=terminadas=respuestas y cero fallos. Con un worker se cotejan las muestras de todos los histogramas.",
        "- Se exige parada normal y duración activa dentro de solicitada ± min(2 s, 10%); se registran duración solicitada, activa y drenaje (test_stopping → test_stop, excluye HTML).",
        "- Connection acquire incluye espera, ping/apertura y preparación transaccional. SQL mide tiempo DBAPI (driver/red/servidor), se solapa con los lookups ORM y no incluye todo el trabajo de estos.",
        "",
        "| workers | usuarios | solicitudes | fallos | RPS | p50 ms | p95 ms | pre-auth p95 ≤ ms | auth p95 ≤ ms | tenancy p95 ≤ ms | init p95 ≤ ms | lock p95 ≤ ms | commit p95 ≤ ms | conexión p95 ≤ ms | usuario p95 ≤ ms | empresa p95 ≤ ms | SQL p95 ≤ ms | solicitada s | activa s | drenaje s | NFR-01 |",
        "|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|:---|",
    ]
    for row in rows:
        values = ["N/D" if row[column] is None else str(row[column]) for column in EVIDENCE_COLUMNS]
        lines.append(f"| {' | '.join(values)} |")
    markdown_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return csv_path


def write_checkout_metric_snapshot(path: Path, metrics: str) -> None:
    """Reconstruct only approved histogram buckets, excluding dynamic labels and PII."""
    snapshot = checkout_metric_snapshot(metrics)
    groups = [
        ("checkout_pre_auth_duration_seconds", "", snapshot.pre_auth_buckets),
        ("checkout_auth_duration_seconds", "", snapshot.auth_buckets),
        *[
            ("checkout_auth_db_duration_seconds", f'stage="{stage}",', buckets)
            for stage, buckets in sorted(snapshot.auth_db_buckets.items())
        ],
        *[
            ("checkout_phase_duration_seconds", f'phase="{phase}",', buckets)
            for phase, buckets in sorted(snapshot.phase_buckets.items())
        ],
    ]
    lines = []
    for name, labels, buckets in groups:
        for bound, count in sorted(buckets.items()):
            bound_label = "+Inf" if math.isinf(bound) else str(bound)
            lines.append(f'{name}_bucket{{{labels}le="{bound_label}"}} {count}')
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def read_final_checkout_stats(path: Path) -> dict:
    """Reject unfinished tasks and failed responses rather than certify partial data."""
    data = json.loads(path.read_text(encoding="utf-8"))
    tolerance = min(2.0, data["requested_seconds"] * 0.1)
    if (
        not data["normal_stop"]
        or data["requested_seconds"] <= 0
        or abs(data["active_seconds"] - data["requested_seconds"]) > tolerance
        or not (data["started"] == data["finished"] == data["requests"] > 0)
        or data["failures"]
    ):
        raise ValueError("Ventana de carga incompleta o con fallos; no se certifica.")
    return {
        "Request Count": data["requests"], "Failure Count": data["failures"],
        "Requests/s": data["rps"], "50%": data["p50_ms"], "95%": data["p95_ms"],
        "drain_seconds": data["drain_seconds"],
        "requested_seconds": data["requested_seconds"], "active_seconds": data["active_seconds"],
    }


def validate_completed_observations(delta: CheckoutMetricSnapshot, requests: int) -> None:
    """A successful single-worker run must contain the same completed population."""
    groups = [delta.pre_auth_buckets, delta.auth_buckets]
    groups.extend(delta.phase_buckets.get(phase, {}) for phase in CHECKOUT_PHASES)
    groups.extend(delta.auth_db_buckets.get(stage, {}) for stage in CHECKOUT_AUTH_DB_STAGES)
    if any(buckets.get(math.inf) != requests for buckets in groups):
        raise ValueError("Las muestras de checkout no coinciden con las respuestas finales.")


def run_locust_checkout(
    target: str,
    users: int,
    fixture_path: Path,
    prefix: Path,
    spawn_rate: int,
    run_time: str,
) -> None:
    """Run one synthetic checkout-only level using a temporary fixture file."""
    seconds = profile_duration_seconds(run_time)
    subprocess.run(
        [
            sys.executable,
            "-m",
            "locust",
            "-f",
            "tests/stress/locust_checkout_only.py",
            "--host",
            target,
            "--headless",
            "--only-summary",
            "--users",
            str(users),
            "--spawn-rate",
            str(min(spawn_rate, users)),
            "--stop-timeout",
            "45",
            "--csv",
            str(prefix),
            "--html",
            str(prefix.with_suffix(".html")),
        ],
        cwd=PROJECT_ROOT,
        env={**os.environ, "S4_6_LOCUST_FIXTURE": str(fixture_path),
             "S4_6_PROFILE_RUN_TIME": f"{seconds}s",
             "S4_6_FINAL_STATS": str(prefix.with_name(f"{prefix.name}-final.json"))},
        check=True,
        timeout=seconds + 45 + 120,  # active + drain + bounded startup/report allowance
    )


def run_profile_matrix(
    *,
    database_url: str,
    evidence_dir: Path,
    run_time: str,
    spawn_rate: int,
    stamp: str | None = None,
    docker_internal: bool = False,
) -> Path:
    """Measure the approved local matrix and return its credential-free summary."""
    database_url = validate_test_database_url(
        database_url, allow_docker_internal=docker_internal
    )
    validate_profile_matrix(PROFILE_USERS, PROFILE_WORKERS)
    if spawn_rate <= 0:
        raise ValueError("El spawn rate debe ser mayor que cero.")
    run_time = f"{profile_duration_seconds(run_time)}s"
    evidence_dir.mkdir(parents=True, exist_ok=True)
    run_migrations(database_url)
    stamp = stamp or datetime.now(UTC).strftime("%Y-%m-%dT%H%M%SZ")
    _, markdown_path = profile_evidence_paths(evidence_dir, stamp)
    rows: list[dict[str, int | float | str | None]] = []

    for workers in PROFILE_WORKERS:
        port = reserve_local_port()
        target = f"http://127.0.0.1:{port}"
        process = launch_local_uvicorn(
            port, workers, database_url, docker_internal=docker_internal
        )
        try:
            wait_for_live_health(target)
            for users in PROFILE_USERS:
                fixture_path = checkout_fixture_path()
                prefix = evidence_dir / f"s4-6d-checkout-capacity-{stamp}-w{workers}-u{users}"
                try:
                    create_checkout_fixtures(target, users, fixture_path)
                    metrics_before = (
                        fetch_prometheus_metrics(target) if workers == 1 else None
                    )
                    if metrics_before is not None:
                        write_checkout_metric_snapshot(
                            prefix.with_name(f"{prefix.name}-metrics-before.prom"), metrics_before
                        )
                    run_locust_checkout(
                        target,
                        users,
                        fixture_path,
                        prefix,
                        spawn_rate,
                        run_time,
                    )
                    metrics_after = (
                        fetch_prometheus_metrics(target) if workers == 1 else None
                    )
                    final_stats = read_final_checkout_stats(prefix.with_name(f"{prefix.name}-final.json"))
                    if metrics_after is not None:
                        write_checkout_metric_snapshot(
                            prefix.with_name(f"{prefix.name}-metrics-after.prom"), metrics_after
                        )
                    rows.append(
                        build_profile_row(
                            workers=workers,
                            users=users,
                            stats_path=prefix.with_name(f"{prefix.name}_stats.csv"),
                            metrics_before=metrics_before,
                            metrics_after=metrics_after,
                            final_stats=final_stats,
                        )
                    )
                finally:
                    cleanup_fixture_file(fixture_path)
        finally:
            terminate_owned_process(process)
    write_profile_evidence(rows, markdown_path)
    return markdown_path


def parse_args() -> argparse.Namespace:
    """Parse explicit local-test inputs; no production target has a default."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database-url", required=True, help="PostgreSQL local de prueba.")
    parser.add_argument(
        "--evidence-dir",
        type=Path,
        default=PROJECT_ROOT / "docs" / "audits" / "evidence",
        help="Destino versionable para evidencia sin fixtures.",
    )
    parser.add_argument("--run-time", default="30s", help="Duración por nivel de carga.")
    parser.add_argument("--spawn-rate", type=int, default=10)
    parser.add_argument(
        "--docker-internal",
        action="store_true",
        help="Permite exclusivamente s4_6_postgres dentro del Compose diagnóstico.",
    )
    return parser.parse_args()


def main() -> int:
    """Execute the finite matrix and print only the resulting evidence path."""
    args = parse_args()
    evidence = run_profile_matrix(
        database_url=args.database_url,
        evidence_dir=args.evidence_dir,
        run_time=args.run_time,
        spawn_rate=args.spawn_rate,
        docker_internal=args.docker_internal,
    )
    print(f"Perfil S4-6D finalizado. Evidencia: {evidence}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
