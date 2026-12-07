"""Run the S4-6 synthetic Locust workload against an isolated local service.

This script deliberately rejects remote targets and ordinary database names.  It
is an evidence tool, never a production load-test launcher.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

LOCAL_HOSTS = {"127.0.0.1", "::1", "localhost"}
DOCKER_INTERNAL_TEST_HOST = "s4_6_postgres"
TEST_DATABASE_NAME = re.compile(r"(?:test|s4[_-]?6|locust)", re.IGNORECASE)
PROJECT_ROOT = Path(__file__).resolve().parents[1]
CHECKOUT_PHASES = frozenset({"tenancy", "sale_initialize", "stock_lock", "commit"})


def checkout_fixture_path() -> Path:
    """Return a unique fixture path under the operating system temporary directory."""
    return Path(tempfile.gettempdir()).resolve() / f"gestion-neiva-s4-6-{uuid.uuid4().hex}.json"


def cleanup_fixture_file(fixture_path: Path) -> None:
    """Remove transient synthetic tokens without raising when setup failed early."""
    fixture_path.unlink(missing_ok=True)


def validate_local_http_target(value: str) -> str:
    """Return a normalized local HTTP target or raise before any request."""
    parsed = urlparse(value)
    if parsed.scheme != "http" or parsed.hostname not in LOCAL_HOSTS:
        raise ValueError("El host de carga debe ser HTTP local (localhost o 127.0.0.1).")
    if parsed.path not in {"", "/"} or parsed.query or parsed.fragment:
        raise ValueError("El host de carga no debe incluir ruta, query ni fragmento.")
    return value.rstrip("/")


def validate_test_database_url(value: str, *, allow_docker_internal: bool = False) -> str:
    """Reject remote and non-test PostgreSQL URLs before migrations can run."""
    parsed = urlparse(value)
    if parsed.scheme not in {"postgres", "postgresql"}:
        raise ValueError("DATABASE_URL debe usar el esquema PostgreSQL.")
    allowed_hosts = LOCAL_HOSTS | ({DOCKER_INTERNAL_TEST_HOST} if allow_docker_internal else set())
    if parsed.hostname not in allowed_hosts:
        if allow_docker_internal:
            raise ValueError(
                f"Docker interno solo permite el host {DOCKER_INTERNAL_TEST_HOST}."
            )
        raise ValueError("DATABASE_URL debe apuntar a PostgreSQL local.")
    database_name = parsed.path.lstrip("/")
    if not TEST_DATABASE_NAME.search(database_name):
        raise ValueError("La base debe contener test, s4_6 o locust en su nombre.")
    return value


def _request_json(
    method: str,
    url: str,
    payload: dict[str, object] | None = None,
    token: str | None = None,
) -> tuple[int, dict[str, object]]:
    headers = {"Accept": "application/json"}
    body = None
    if payload is not None:
        body = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = Request(url, data=body, headers=headers, method=method)
    try:
        with urlopen(request, timeout=15) as response:  # noqa: S310 -- host is validated local
            return response.status, json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        response_body = exc.read().decode("utf-8")
        try:
            return exc.code, json.loads(response_body)
        except json.JSONDecodeError:
            return exc.code, {"raw_error": response_body}
    except Exception as exc:  # pragma: no cover - message preserves the local failure cause
        raise RuntimeError(f"Solicitud de smoke falló para {method} {url}: {exc}") from exc


def run_smoke(target: str) -> None:
    """Exercise registration, authenticated product creation and one POS sale."""
    suffix = uuid.uuid4().hex[:10]
    registration = {
        "nombre_comercial": f"Tienda carga {suffix}",
        "nit_o_cedula": f"load-{suffix}",
        "email": f"load-{suffix}@example.com",
        "password": "CargaLocalSegura123!",
        "rol": "admin",
    }
    status, registered = _request_json(
        "POST", f"{target}/api/v1/auth/registro-completo", registration
    )
    if status != 201:
        raise RuntimeError(f"Smoke registro devolvió HTTP {status}: {registered}")
    token = str(registered.get("access_token", ""))
    empresa = registered.get("usuario")
    if not token or not isinstance(empresa, dict) or not empresa.get("empresa_id"):
        raise RuntimeError("Smoke registro no devolvió token y empresa esperados.")
    empresa_id = str(empresa["empresa_id"])

    product = {
        "nombre": f"Producto carga {suffix}",
        "codigo_barras": f"load-{suffix}",
        "precio_costo": 1000,
        "precio_venta": 2000,
        "cantidad_actual": 10,
        "unidad_medida": "unidad",
    }
    status, created = _request_json("POST", f"{target}/api/v1/productos", product, token)
    if status != 201 or not created.get("id"):
        raise RuntimeError(f"Smoke producto devolvió HTTP {status}: {created}")

    sale = {"detalles": [{"producto_id": created["id"], "cantidad": 1}]}
    status, _ = _request_json("POST", f"{target}/api/v1/ventas/{empresa_id}", sale, token)
    if status != 201:
        raise RuntimeError(f"Smoke venta devolvió HTTP {status}: {_}")


def create_checkout_fixtures(target: str, users: int, fixture_path: Path) -> None:
    """Create independent synthetic tenants/products before the Locust clock starts.

    The generated file lives in the operating-system temporary directory and is
    deleted by the caller.  It is deliberately never stored as audit evidence:
    it contains short-lived synthetic JWTs.
    """

    fixtures: list[dict[str, str]] = []
    for ordinal in range(1, users + 1):
        suffix = uuid.uuid4().hex[:10]
        registration = {
            "nombre_comercial": f"Tienda checkout {suffix}",
            "nit_o_cedula": f"checkout-{suffix}",
            "email": f"checkout-{suffix}@example.com",
            "password": "CargaLocalSegura123!",
            "rol": "admin",
        }
        status, registered = _request_json(
            "POST", f"{target}/api/v1/auth/registro-completo", registration
        )
        if status != 201:
            raise RuntimeError(f"Fixture {ordinal} registro devolvió HTTP {status}: {registered}")
        token = str(registered.get("access_token", ""))
        usuario = registered.get("usuario")
        if not token or not isinstance(usuario, dict) or not usuario.get("empresa_id"):
            raise RuntimeError(f"Fixture {ordinal} registro no devolvió token y empresa esperados.")
        empresa_id = str(usuario["empresa_id"])

        product = {
            "nombre": f"Producto checkout {suffix}",
            "codigo_barras": f"checkout-{suffix}",
            "precio_costo": 1000,
            "precio_venta": 2000,
            "cantidad_actual": 10_000,
            "unidad_medida": "unidad",
        }
        status, created = _request_json("POST", f"{target}/api/v1/productos", product, token)
        if status != 201 or not created.get("id"):
            raise RuntimeError(f"Fixture {ordinal} producto devolvió HTTP {status}: {created}")
        fixtures.append(
            {
                "token": token,
                "empresa_id": empresa_id,
                "producto_id": str(created["id"]),
            }
        )

    fixture_path.write_text(json.dumps(fixtures), encoding="utf-8")


def run_migrations(database_url: str) -> None:
    env = {**os.environ, "DATABASE_URL": database_url, "ENVIRONMENT": "test"}
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=PROJECT_ROOT,
        env=env,
        check=True,
    )


def locate_stats_row(csv_path: Path, request_type: str, name: str) -> dict[str, str]:
    with csv_path.open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            if row.get("Type") == request_type and row.get("Name") == name:
                return row
    raise RuntimeError(f"Locust no produjo estadísticas para {request_type} {name}.")


def checkout_phase_p95_bounds(metrics: str) -> dict[str, float]:
    """Return the smallest observed histogram bucket containing the 95th percentile.

    Histogram buckets provide an upper bound, not an exact latency value.  The
    evidence names that limitation instead of inventing a more precise metric.
    """

    bucket_pattern = re.compile(
        r'^checkout_phase_duration_seconds_bucket\{(?P<labels>[^}]*)\}\s+(?P<count>\S+)$'
    )
    buckets: dict[str, list[tuple[float, float]]] = {}
    for line in metrics.splitlines():
        match = bucket_pattern.match(line)
        if not match:
            continue
        labels = dict(
            label.split("=", 1) for label in match["labels"].split(",") if "=" in label
        )
        phase = labels.get("phase", "").strip('"')
        upper_bound = labels.get("le", "").strip('"')
        if phase not in CHECKOUT_PHASES or upper_bound == "+Inf":
            continue
        buckets.setdefault(phase, []).append((float(upper_bound), float(match["count"])))

    p95_bounds: dict[str, float] = {}
    for phase, phase_buckets in buckets.items():
        ordered = sorted(phase_buckets)
        total = ordered[-1][1]
        for upper_bound, count in ordered:
            if count >= total * 0.95:
                p95_bounds[phase] = upper_bound
                break
    return p95_bounds


def fetch_prometheus_metrics(target: str) -> str:
    request = Request(f"{target}/metrics", headers={"Accept": "text/plain"})
    with urlopen(request, timeout=15) as response:  # noqa: S310 -- host is validated local
        return response.read().decode("utf-8")


def evaluate_nfr01_status(checkout_p95_ms: float, phase_p95_bounds: dict[str, float]) -> str:
    """Apply the strict NFR target without treating missing diagnostic data as success."""

    if checkout_p95_ms >= 300 or set(phase_p95_bounds) != CHECKOUT_PHASES:
        return "FAIL"
    return "PASS"


def validate_nfr01_users(users: int) -> None:
    """Preserve the fixed official NFR-01 workload separate from diagnostics."""
    if users != 50:
        raise ValueError("S4-6 exige exactamente 50 usuarios virtuales para NFR-01.")


def write_summary(
    prefix: Path,
    users: int,
    runtime: str,
    database_url: str,
    phase_p95_bounds: dict[str, float],
) -> Path:
    stats_path = prefix.with_name(f"{prefix.name}_stats.csv")
    aggregate = locate_stats_row(stats_path, "", "Aggregated")
    checkout = locate_stats_row(stats_path, "POST", "/api/v1/ventas/:empresa_id")
    summary = prefix.with_name(f"{prefix.name}_summary.md")
    database_name = urlparse(database_url).path.lstrip("/")
    checkout_p95 = float(checkout["95%"])
    nfr_status = evaluate_nfr01_status(checkout_p95, phase_p95_bounds)
    summary.write_text(
        "\n".join(
            [
                "# Evidencia Locust S4-6",
                "",
                f"- Fecha UTC: {datetime.now(UTC).isoformat()}",
                "- Alcance: carga sintética local; no se usaron datos de tiendas reales.",
                f"- Base de prueba: `{database_name}`",
                f"- Usuarios virtuales: {users}",
                f"- Duración configurada: {runtime}",
                f"- Solicitudes agregadas: {aggregate.get('Request Count', 'N/D')}",
                f"- Fallos agregados: {aggregate.get('Failure Count', 'N/D')}",
                f"- Checkout POS (`POST /ventas/:empresa_id`) solicitudes: {checkout.get('Request Count', 'N/D')}",
                f"- Checkout POS p95 (ms): {checkout['95%']}",
                "- Fases instrumentadas: cotas superiores p95 de histogramas Prometheus (ms).",
                *[
                    (
                        f"  - {phase}: {phase_p95_bounds[phase] * 1000:.2f} ms"
                        if phase in phase_p95_bounds
                        else f"  - {phase}: N/D (sin observación)"
                    )
                    for phase in sorted(CHECKOUT_PHASES)
                ],
                "- Meta NFR-01: checkout p95 < 300 ms a 50 usuarios virtuales.",
                f"- Estado NFR-01: **{nfr_status}**",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    return summary


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database-url", required=True, help="PostgreSQL local de prueba.")
    parser.add_argument("--host", default="http://127.0.0.1:8099", help="API local ya iniciada.")
    parser.add_argument("--users", type=int, default=50)
    parser.add_argument("--spawn-rate", type=int, default=10)
    parser.add_argument("--run-time", default="60s")
    parser.add_argument("--evidence-dir", type=Path, default=PROJECT_ROOT / "docs" / "audits" / "evidence")
    parser.add_argument("--skip-migrations", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    target = validate_local_http_target(args.host)
    database_url = validate_test_database_url(args.database_url)
    validate_nfr01_users(args.users)
    if not args.skip_migrations:
        run_migrations(database_url)

    args.evidence_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y-%m-%dT%H%M%SZ")
    prefix = args.evidence_dir / f"s4-6-locust-{stamp}"
    fixture_path = checkout_fixture_path()
    try:
        create_checkout_fixtures(target, args.users, fixture_path)
        command = [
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
            str(args.users),
            "--spawn-rate",
            str(args.spawn_rate),
            "--run-time",
            args.run_time,
            "--csv",
            str(prefix),
            "--html",
            str(prefix.with_suffix(".html")),
        ]
        started = time.monotonic()
        locust_env = {**os.environ, "S4_6_LOCUST_FIXTURE": str(fixture_path)}
        subprocess.run(command, cwd=PROJECT_ROOT, env=locust_env, check=True)
    finally:
        cleanup_fixture_file(fixture_path)
    elapsed = time.monotonic() - started
    phase_p95_bounds = checkout_phase_p95_bounds(fetch_prometheus_metrics(target))
    summary = write_summary(prefix, args.users, args.run_time, database_url, phase_p95_bounds)
    print(f"Locust finalizó en {elapsed:.2f}s. Evidencia: {summary}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
