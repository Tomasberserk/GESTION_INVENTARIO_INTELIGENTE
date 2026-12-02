"""TDD tests for S4-5: real Prometheus metrics, split health probes, and CI/CD alignment."""
import re
import uuid
from pathlib import Path

import yaml

from app import main as main_module
from app.database import get_db

REPO_ROOT = Path(__file__).resolve().parents[2]


def _extract_metric_value(metrics_text: str, metric_name: str) -> float:
    pattern = re.compile(rf"^{re.escape(metric_name)}(?:\{{[^}}]*\}})?\s+([0-9eE.+\-]+)$", re.MULTILINE)
    matches = pattern.findall(metrics_text)
    if not matches:
        return 0.0
    return sum(float(v) for v in matches)


def _register_admin(client, suffix: str) -> tuple[dict[str, str], str, str, str]:
    email = f"s45_{suffix}_{uuid.uuid4().hex[:6]}@example.com"
    resp = client.post(
        "/api/v1/auth/registro-completo",
        json={
            "nombre_comercial": f"Tienda S45 {suffix}",
            "nit_o_cedula": f"945-{uuid.uuid4().hex[:8]}",
            "email": email,
            "password": "Password123!",
            "rol": "admin",
        },
    )
    assert resp.status_code == 201, resp.text
    payload = resp.json()
    token = payload["access_token"]
    empresa_id = payload["usuario"]["empresa_id"]
    return {"Authorization": f"Bearer {token}"}, empresa_id, token, email


# =============================================================================
# 1. Health Liveness & Readiness Probes
# =============================================================================


def test_health_live_returns_200_without_touching_db_or_redis(client, monkeypatch):
    """GET /health/live must return 200 without querying PostgreSQL or pinging Redis."""
    original_override = main_module.app.dependency_overrides.get(get_db)

    def _forbid_db():
        raise AssertionError("/health/live must not open or query a DB session")

    def _forbid_redis():
        raise AssertionError("/health/live must not ping Redis")

    main_module.app.dependency_overrides[get_db] = _forbid_db
    monkeypatch.setattr(main_module, "_check_redis_health", _forbid_redis)
    try:
        resp = client.get("/health/live")
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["status"] == "ok"
        assert body["version"] == "2.0.0"
    finally:
        if original_override is not None:
            main_module.app.dependency_overrides[get_db] = original_override
        else:
            main_module.app.dependency_overrides.pop(get_db, None)


def test_health_ready_four_combinations_and_legacy_health_aliases(client, monkeypatch):
    """Verify all 4 readiness combinations and /health, /api/health, /api/v1/health compatibility."""
    # Case 2: DB connected + Redis connected -> 200, status="ok"
    monkeypatch.setenv("HEALTH_REQUIRE_REDIS", "false")
    monkeypatch.setattr(main_module, "_check_redis_health", lambda: "connected")
    for path in ("/health/ready", "/health", "/api/health", "/api/v1/health"):
        resp = client.get(path)
        assert resp.status_code == 200, f"{path}: {resp.text}"
        assert resp.json() == {
            "status": "ok",
            "version": "2.0.0",
            "db": "connected",
            "redis": "connected",
        }

    # Case 3: DB connected + Redis not_configured/disconnected + HEALTH_REQUIRE_REDIS=false -> 200, degraded
    monkeypatch.setenv("HEALTH_REQUIRE_REDIS", "false")
    for redis_state in ("not_configured", "disconnected"):
        monkeypatch.setattr(main_module, "_check_redis_health", lambda s=redis_state: s)
        for path in ("/health/ready", "/health"):
            resp = client.get(path)
            assert resp.status_code == 200, f"{path} ({redis_state}): {resp.text}"
            assert resp.json() == {
                "status": "degraded",
                "version": "2.0.0",
                "db": "connected",
                "redis": redis_state,
            }

    # Case 4: DB connected + Redis unavailable + HEALTH_REQUIRE_REDIS=true -> 503, degraded
    monkeypatch.setenv("HEALTH_REQUIRE_REDIS", "true")
    for redis_state in ("not_configured", "disconnected"):
        monkeypatch.setattr(main_module, "_check_redis_health", lambda s=redis_state: s)
        for path in ("/health/ready", "/health"):
            resp = client.get(path)
            assert resp.status_code == 503, f"{path} ({redis_state}): {resp.text}"
            assert resp.json() == {
                "status": "degraded",
                "version": "2.0.0",
                "db": "connected",
                "redis": redis_state,
            }

    # Case 1: DB disconnected -> 503, degraded (even if Redis is connected and require_redis=false)
    monkeypatch.setenv("HEALTH_REQUIRE_REDIS", "false")
    monkeypatch.setattr(main_module, "_check_redis_health", lambda: "connected")
    original_override = main_module.app.dependency_overrides.get(get_db)

    class _BrokenSession:
        def execute(self, *_args, **_kwargs):
            raise RuntimeError("PostgreSQL unreachable")

    def _broken_db():
        yield _BrokenSession()

    main_module.app.dependency_overrides[get_db] = _broken_db
    try:
        for path in ("/health/ready", "/health"):
            resp = client.get(path)
            assert resp.status_code == 503, f"{path}: {resp.text}"
            assert resp.json() == {
                "status": "degraded",
                "version": "2.0.0",
                "db": "disconnected",
                "redis": "connected",
            }
    finally:
        if original_override is not None:
            main_module.app.dependency_overrides[get_db] = original_override
        else:
            main_module.app.dependency_overrides.pop(get_db, None)


# =============================================================================
# 2. Real Prometheus Metrics & Privacy/Cardinality Guard
# =============================================================================


def test_metrics_endpoint_exposes_required_metrics_without_secrets_or_pii(client):
    """GET /metrics exposes real Prometheus metrics with templated routes and zero PII/secrets."""
    headers, empresa_id, token, email = _register_admin(client, "metrics")

    # Hit templated tenant endpoint, agent endpoint (401/403 or 200), and unmatched 404 route
    dash = client.get(f"/api/v1/dashboard/{empresa_id}", headers=headers)
    assert dash.status_code == 200
    client.post("/api/agente/mensaje", json={"mensaje": "secreto-usuario-xyz"})
    client.get("/ruta-inexistente/token-sensible-999")

    resp = client.get("/metrics")
    assert resp.status_code == 200, resp.text
    assert "text/plain" in resp.headers.get("content-type", "")

    body = resp.text
    assert "http_requests_total" in body
    assert "http_request_duration_seconds" in body
    assert "sales_completed_total" in body

    # Templated routes must be used instead of raw UUIDs or arbitrary paths
    assert 'route="/dashboard/{empresa_id}"' in body or 'route="/api/v1/dashboard/{empresa_id}"' in body
    assert 'route="/agente/mensaje"' in body or 'route="/api/agente/mensaje"' in body
    assert 'route="unmatched"' in body

    # Privacy & security guard: zero secrets, JWT, email, empresa_id, or user message leakage
    for sensitive in (token, email, empresa_id, "secreto-usuario-xyz", "token-sensible-999", "pytest-secret-key"):
        assert sensitive not in body, f"Sensitive value leaked into /metrics: {sensitive}"
    assert "empresa_id=" not in body


def test_sales_completed_total_increments_only_after_persisted_sale(client):
    """Successful sale increments sales_completed_total by 1; failed sales leave it unchanged."""
    headers_a, empresa_a, _, _ = _register_admin(client, "sales_a")
    headers_b, _, _, _ = _register_admin(client, "sales_b")

    prod_resp = client.post(
        "/api/v1/productos",
        headers=headers_a,
        json={
            "nombre": "Panela S45 500g",
            "codigo_barras": f"770945{uuid.uuid4().hex[:6]}",
            "precio_costo": 2000.0,
            "precio_venta": 3500.0,
            "cantidad_actual": 2.0,
            "unidad_medida": "unidad",
        },
    )
    assert prod_resp.status_code == 201, prod_resp.text
    prod_id = prod_resp.json()["id"]

    before_resp = client.get("/metrics")
    assert before_resp.status_code == 200
    before_count = _extract_metric_value(before_resp.text, "sales_completed_total")

    # 1. Failed sale (insufficient stock -> 422) must NOT increment counter
    fail_stock = client.post(
        f"/api/v1/ventas/{empresa_a}",
        headers=headers_a,
        json={"detalles": [{"producto_id": prod_id, "cantidad": 10.0}]},
    )
    assert fail_stock.status_code == 422
    after_fail_stock = _extract_metric_value(client.get("/metrics").text, "sales_completed_total")
    assert after_fail_stock == before_count

    # 2. Failed sale (cross-tenant -> 403) must NOT increment counter
    fail_tenant = client.post(
        f"/api/v1/ventas/{empresa_a}",
        headers=headers_b,
        json={"detalles": [{"producto_id": prod_id, "cantidad": 1.0}]},
    )
    assert fail_tenant.status_code == 403
    after_fail_tenant = _extract_metric_value(client.get("/metrics").text, "sales_completed_total")
    assert after_fail_tenant == before_count

    # 3. Successful persisted sale -> increments sales_completed_total by exactly 1
    ok_sale = client.post(
        f"/api/v1/ventas/{empresa_a}",
        headers=headers_a,
        json={"detalles": [{"producto_id": prod_id, "cantidad": 1.0}]},
    )
    assert ok_sale.status_code == 201, ok_sale.text
    after_ok = _extract_metric_value(client.get("/metrics").text, "sales_completed_total")
    assert after_ok == before_count + 1.0


# =============================================================================
# 3. CI/CD Workflow, Render, and Env Alignment
# =============================================================================


def test_ci_workflow_declares_package_tag_trigger_and_guarded_production_deploy():
    """Verify .github/workflows/ci.yml has package docker build, v*.*.* trigger, and guarded deploy."""
    workflow = yaml.safe_load((REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))
    triggers = workflow.get("on") or workflow.get(True)
    assert triggers is not None

    push_cfg = triggers.get("push", {})
    assert "v*.*.*" in push_cfg.get("tags", []), "CI must trigger on semantic tags v*.*.*"
    assert "main" in push_cfg.get("branches", [])

    jobs = workflow["jobs"]
    assert "backend-and-governance" in jobs
    assert "frontend-verify" in jobs
    assert "package" in jobs, "CI must declare package job"
    assert "deploy" in jobs, "CI must declare deploy job"

    package_job = jobs["package"]
    package_needs = package_job.get("needs", [])
    assert set(package_needs) == {"backend-and-governance", "frontend-verify"}
    package_steps_text = "\n".join(str(step.get("run", "")) for step in package_job.get("steps", []))
    assert "docker build" in package_steps_text

    deploy_job = jobs["deploy"]
    deploy_needs = deploy_job.get("needs", [])
    if isinstance(deploy_needs, str):
        deploy_needs = [deploy_needs]
    assert "package" in deploy_needs
    assert deploy_job.get("environment") == "production"

    deploy_if = str(deploy_job.get("if", ""))
    assert "refs/tags/v" in deploy_if, "deploy job must run strictly on release tags v*"
    assert "github.event_name == 'push'" in deploy_if

    deploy_serialized = yaml.safe_dump(deploy_job)
    assert "secrets.RENDER_DEPLOY_HOOK_URL" in deploy_serialized
    assert "secrets.VERCEL_DEPLOY_HOOK_URL" in deploy_serialized
    assert "curl --fail" in deploy_serialized
    assert "GITHUB_SHA" in deploy_serialized
    assert "ref=" in deploy_serialized
    assert "?ref=" in deploy_serialized and "&ref=" in deploy_serialized


def test_render_yaml_and_env_example_align_python_312_and_safe_defaults():
    """render.yaml uses Python 3.12, autoDeployTrigger: off, sync:false secrets, and clean .env.example."""
    render_text = (REPO_ROOT / "render.yaml").read_text(encoding="utf-8")
    render_cfg = yaml.safe_load(render_text)
    service = render_cfg["services"][0]
    assert re.search(r'^\s+autoDeployTrigger:\s*"off"\s*$', render_text, re.MULTILINE), (
        'render.yaml web service must declare \'autoDeployTrigger: "off"\''
    )
    assert service["autoDeployTrigger"] == "off"
    env_vars = {item["key"]: item for item in service["envVars"]}

    assert str(env_vars["PYTHON_VERSION"]["value"]).startswith("3.12")
    assert str(env_vars["HEALTH_REQUIRE_REDIS"]["value"]).lower() == "false"
    for secret_key in ("DATABASE_URL", "REDIS_URL", "SUPERADMIN_KEY", "GEMINI_API_KEY", "GROQ_API_KEY"):
        assert env_vars[secret_key].get("sync") is False, f"{secret_key} must use sync: false"
        assert "value" not in env_vars[secret_key], f"{secret_key} must not hardcode a value"

    env_example = (REPO_ROOT / ".env.example").read_text(encoding="utf-8")
    assert "HEALTH_REQUIRE_REDIS=false" in env_example
    assert "METRICS_ENABLED=true" in env_example
    assert "FRONTEND_URL=" in env_example
    assert "GEMINI_MODEL=gemini-2.5-flash" in env_example


def test_dockerfile_uses_python_312_and_exec_form_cmd_with_port():
    """Dockerfile must align with Python 3.12 and use JSON exec-form CMD with $PORT expansion."""
    dockerfile_text = (REPO_ROOT / "Dockerfile").read_text(encoding="utf-8")
    lines = [line.strip() for line in dockerfile_text.splitlines() if line.strip()]

    assert "FROM python:3.12-slim" in lines, (
        "Dockerfile must declare exact base image 'FROM python:3.12-slim'"
    )
    assert (
        'CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port $PORT"]' in lines
    ), "Dockerfile must use JSON exec-form CMD with exec and $PORT expansion"
