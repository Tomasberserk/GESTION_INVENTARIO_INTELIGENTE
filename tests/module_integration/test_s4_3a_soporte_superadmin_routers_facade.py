"""TDD architectural and behavioral tests for S4-3A (soporte & superadmin facades)."""
import ast
import uuid
from dataclasses import FrozenInstanceError, is_dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi import HTTPException

from app import database as db_module
from app import models
from app.auth_tenancy.api import AuthTenancyFacade
from app.schemas.soporte import TicketCrear, TicketResponder
from app.soporte_crm.api import SoporteCrmFacade

REPO_ROOT = Path(__file__).resolve().parents[2]
SUPERADMIN_KEY = "s43a-superadmin-test-key"


@pytest.fixture(autouse=True)
def _set_superadmin_key(monkeypatch):
    monkeypatch.setenv("SUPERADMIN_KEY", SUPERADMIN_KEY)


def _superadmin_headers() -> dict[str, str]:
    return {"x-superadmin-key": SUPERADMIN_KEY}


def _register_admin(client, suffix: str) -> tuple[dict[str, str], uuid.UUID, uuid.UUID, str]:
    email = f"s43a_{suffix}_{uuid.uuid4().hex[:6]}@example.com"
    resp = client.post(
        "/api/v1/auth/registro-completo",
        json={
            "nombre_comercial": f"Tienda S43A {suffix}",
            "nit_o_cedula": f"943-{uuid.uuid4().hex[:8]}",
            "email": email,
            "password": "Password123!",
            "rol": "admin",
        },
    )
    assert resp.status_code == 201, resp.text
    payload = resp.json()
    headers = {"Authorization": f"Bearer {payload['access_token']}"}
    return (
        headers,
        uuid.UUID(payload["usuario"]["empresa_id"]),
        uuid.UUID(payload["usuario"]["id"]),
        email,
    )


def _deactivate_company(empresa_id: uuid.UUID) -> None:
    db = db_module.SessionLocal()
    try:
        emp = db.query(models.Empresa).filter(models.Empresa.id == empresa_id).one()
        emp.is_active = False
        db.commit()
    finally:
        db.close()


# =============================================================================
# Task 1 — Architectural AST & Facade Surface Contract
# =============================================================================


def test_soporte_and_superadmin_routers_use_only_public_facades_and_no_orm_calls():
    """soporte.py and superadmin.py must not import models, services, *.internal, or call db.*."""
    router_specs = [
        (
            REPO_ROOT / "app" / "routers" / "soporte.py",
            {("app.soporte_crm.api", "SoporteCrmFacade")},
        ),
        (
            REPO_ROOT / "app" / "routers" / "superadmin.py",
            {
                ("app.auth_tenancy.api", "AuthTenancyFacade"),
                ("app.soporte_crm.api", "SoporteCrmFacade"),
            },
        ),
    ]
    forbidden_db_methods = {"query", "add", "commit", "delete", "flush", "execute"}

    for router_path, required_facades in router_specs:
        source = router_path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(router_path))
        found_facades: set[tuple[str, str]] = set()

        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                assert node.module != "app.models" and not node.module.startswith("app.models."), (
                    f"{router_path.name} must not import {node.module}"
                )
                assert not node.module.startswith("app.services"), (
                    f"{router_path.name} must not import {node.module}"
                )
                assert ".internal" not in node.module, (
                    f"{router_path.name} must not import internal module {node.module}"
                )
                if node.module == "app":
                    for alias in node.names:
                        assert alias.name != "models", f"{router_path.name} must not import app.models"
                for pkg, facade_name in required_facades:
                    if node.module in {pkg, f"{pkg}.facade"}:
                        if any(alias.name == facade_name for alias in node.names):
                            found_facades.add((pkg, facade_name))
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name != "app.models" and not alias.name.startswith("app.models."), (
                        f"{router_path.name} must not import {alias.name}"
                    )
                    assert not alias.name.startswith("app.services"), (
                        f"{router_path.name} must not import {alias.name}"
                    )
                    assert ".internal" not in alias.name, (
                        f"{router_path.name} must not import internal module {alias.name}"
                    )
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                if isinstance(node.func.value, ast.Name) and node.func.value.id == "db":
                    assert node.func.attr not in forbidden_db_methods, (
                        f"{router_path.name} must not call db.{node.func.attr}()"
                    )

        missing = required_facades - found_facades
        assert not missing, f"{router_path.name} missing required facade imports: {missing}"


def test_s4_3a_facades_expose_required_methods_and_frozen_dtos(client):
    """Both facades must expose all S4-3A operations returning immutable frozen DTOs."""
    for method in (
        "crear_ticket",
        "listar_tickets_empresa",
        "obtener_ticket",
        "solicitar_upgrade_pro",
        "responder_ticket_usuario",
        "listar_todos_tickets",
        "responder_ticket_superadmin",
    ):
        assert hasattr(SoporteCrmFacade, method), f"SoporteCrmFacade missing {method}()"

    for method in (
        "listar_empresas_admin",
        "actualizar_trial_admin",
        "actualizar_estado_admin",
        "actualizar_plan_admin",
        "desactivar_empresa_admin",
    ):
        assert hasattr(AuthTenancyFacade, method), f"AuthTenancyFacade missing {method}()"

    _, empresa_id, user_id, email = _register_admin(client, "dto")
    db = db_module.SessionLocal()
    try:
        ticket_dto = SoporteCrmFacade.crear_ticket(
            empresa_id=empresa_id,
            usuario_id=user_id,
            usuario_email=email,
            data=TicketCrear(asunto="DTO Ticket", mensaje="Hola"),
            db=db,
        )
        assert is_dataclass(ticket_dto) and not isinstance(ticket_dto, models.SoporteTicket)
        assert isinstance(ticket_dto.mensajes, tuple) and len(ticket_dto.mensajes) == 1
        assert is_dataclass(ticket_dto.mensajes[0]) and not isinstance(
            ticket_dto.mensajes[0], models.SoporteMensaje
        )
        with pytest.raises(FrozenInstanceError):
            ticket_dto.asunto = "Mutado"
        with pytest.raises(FrozenInstanceError):
            ticket_dto.mensajes[0].mensaje = "Mutado"

        ack_dto = SoporteCrmFacade.responder_ticket_superadmin(
            ticket_id=ticket_dto.id,
            data=TicketResponder(mensaje="Respondido"),
            db=db,
        )
        assert is_dataclass(ack_dto)
        with pytest.raises(FrozenInstanceError):
            ack_dto.mensaje = "Mutado"

        companies = AuthTenancyFacade.listar_empresas_admin(db=db)
        assert len(companies) >= 1
        admin_dto = next(c for c in companies if c.id == empresa_id)
        assert is_dataclass(admin_dto) and not isinstance(admin_dto, models.Empresa)
        assert admin_dto.total_usuarios == 1
        with pytest.raises(FrozenInstanceError):
            admin_dto.plan = "premium"
    finally:
        db.close()


# =============================================================================
# Task 2 — Customer & Superadmin Support Behavior
# =============================================================================


def test_customer_support_create_list_detail_and_reply_flow(client):
    """Customer create -> list -> detail -> superadmin reply -> customer reply preserves thread."""
    headers, _, _, _ = _register_admin(client, "flow")

    created = client.post(
        "/soporte/tickets",
        json={"asunto": "Problema caja", "mensaje": "No imprime tirilla"},
        headers=headers,
    )
    assert created.status_code == 201, created.text
    ticket_id = created.json()["id"]
    assert created.json()["estado"] == "abierto"
    assert len(created.json()["mensajes"]) == 1

    listed = client.get("/soporte/tickets", headers=headers)
    assert listed.status_code == 200
    assert any(t["id"] == ticket_id for t in listed.json())

    # Superadmin responds -> estado = respondido
    sa_reply = client.post(
        f"/superadmin/tickets/{ticket_id}/responder",
        json={"mensaje": "Revisa el cable USB"},
        headers=_superadmin_headers(),
    )
    assert sa_reply.status_code == 200
    assert sa_reply.json() == {"mensaje": "Respuesta enviada"}

    # Customer replies -> estado returns to abierto
    cust_reply = client.post(
        f"/soporte/tickets/{ticket_id}/responder",
        json={"mensaje": "Listo, ya revisé"},
        headers=headers,
    )
    assert cust_reply.status_code == 200
    assert cust_reply.json() == {"mensaje": "Respuesta enviada"}

    detail = client.get(f"/soporte/tickets/{ticket_id}", headers=headers)
    assert detail.status_code == 200
    assert detail.json()["estado"] == "abierto"
    assert len(detail.json()["mensajes"]) == 3


def test_upgrade_request_is_idempotent(client):
    """Duplicate upgrade request must return 409 and create no second active ticket."""
    headers, empresa_id, _, _ = _register_admin(client, "upgrade")

    first = client.post("/soporte/solicitar-upgrade", headers=headers)
    assert first.status_code == 201, first.text
    first_id = first.json()["ticket_id"]

    second = client.post("/soporte/solicitar-upgrade", headers=headers)
    assert second.status_code == 409
    assert "upgrade ya fue solicitado" in second.json()["detail"].lower()

    db = db_module.SessionLocal()
    try:
        active_upgrade_count = (
            db.query(models.SoporteTicket)
            .filter(
                models.SoporteTicket.empresa_id == empresa_id,
                models.SoporteTicket.asunto.ilike("%Solicitud de upgrade%"),
                models.SoporteTicket.is_active.is_(True),
            )
            .count()
        )
        assert active_upgrade_count == 1
        assert first_id
    finally:
        db.close()


def test_ticket_detail_and_reply_reject_foreign_tenant(client):
    """A tenant must not read or reply to another tenant's ticket (404)."""
    headers_a, _, _, _ = _register_admin(client, "iso_a")
    headers_b, _, _, _ = _register_admin(client, "iso_b")

    created = client.post(
        "/soporte/tickets",
        json={"asunto": "Ticket Privado A", "mensaje": "Secreto"},
        headers=headers_a,
    )
    assert created.status_code == 201
    ticket_id = created.json()["id"]

    assert client.get(f"/soporte/tickets/{ticket_id}", headers=headers_b).status_code == 404
    assert (
        client.post(
            f"/soporte/tickets/{ticket_id}/responder",
            json={"mensaje": "Intento cross-tenant"},
            headers=headers_b,
        ).status_code
        == 404
    )


def test_support_writes_keep_uniform_active_company_404(client):
    """Inactive and nonexistent companies receive identical 404 before any support write."""
    _, inactive_empresa_id, inactive_user_id, inactive_email = _register_admin(client, "inact")
    _deactivate_company(inactive_empresa_id)
    missing_empresa_id = uuid.uuid4()

    db = db_module.SessionLocal()
    try:
        with pytest.raises(HTTPException) as exc_inactive:
            SoporteCrmFacade.crear_ticket(
                empresa_id=inactive_empresa_id,
                usuario_id=inactive_user_id,
                usuario_email=inactive_email,
                data=TicketCrear(asunto="Inactiva", mensaje="No guardar"),
                db=db,
            )

        with pytest.raises(HTTPException) as exc_missing:
            SoporteCrmFacade.crear_ticket(
                empresa_id=missing_empresa_id,
                usuario_id=uuid.uuid4(),
                usuario_email="ghost@example.com",
                data=TicketCrear(asunto="Inexistente", mensaje="No guardar"),
                db=db,
            )

        with pytest.raises(HTTPException) as exc_upgrade_inactive:
            SoporteCrmFacade.solicitar_upgrade_pro(
                empresa_id=inactive_empresa_id,
                usuario_id=inactive_user_id,
                usuario_email=inactive_email,
                db=db,
            )

        assert exc_inactive.value.status_code == 404
        assert exc_missing.value.status_code == 404
        assert exc_upgrade_inactive.value.status_code == 404
        assert (
            exc_inactive.value.detail
            == exc_missing.value.detail
            == exc_upgrade_inactive.value.detail
            == "Empresa no encontrada"
        )
    finally:
        db.close()


# =============================================================================
# Task 3 — Superadmin Company Administration Behavior
# =============================================================================


def test_superadmin_administers_inactive_company(client):
    """Superadmin can list inactive companies, update trial/status/plan, and soft-delete (204)."""
    _, empresa_id, _, _ = _register_admin(client, "sa_inact")

    # Logical delete via superadmin DELETE -> 204 and row remains in DB with is_active=False
    del_resp = client.delete(f"/superadmin/empresas/{empresa_id}", headers=_superadmin_headers())
    assert del_resp.status_code == 204

    db = db_module.SessionLocal()
    try:
        emp = db.query(models.Empresa).filter(models.Empresa.id == empresa_id).one()
        assert emp.is_active is False
    finally:
        db.close()

    # Superadmin list STILL includes inactive company with accurate user count
    list_resp = client.get("/superadmin/empresas", headers=_superadmin_headers())
    assert list_resp.status_code == 200
    found = next((c for c in list_resp.json() if c["id"] == str(empresa_id)), None)
    assert found is not None
    assert found["is_active"] is False
    assert found["total_usuarios"] == 1

    # Update trial on inactive company -> 200
    new_trial = (datetime.now(timezone.utc) + timedelta(days=30)).isoformat()
    trial_resp = client.put(
        f"/superadmin/empresas/{empresa_id}/trial",
        json={"trial_expires_at": new_trial},
        headers=_superadmin_headers(),
    )
    assert trial_resp.status_code == 200, trial_resp.text
    assert trial_resp.json()["mensaje"] == "Trial actualizado"

    # Update plan on inactive company -> 200
    plan_resp = client.put(
        f"/superadmin/empresas/{empresa_id}/plan",
        json={"plan": "pro"},
        headers=_superadmin_headers(),
    )
    assert plan_resp.status_code == 200, plan_resp.text
    assert plan_resp.json() == {"mensaje": "Plan actualizado", "plan": "pro"}

    # Reactivate company via status endpoint -> 200
    status_resp = client.put(
        f"/superadmin/empresas/{empresa_id}/status",
        json={"is_active": True},
        headers=_superadmin_headers(),
    )
    assert status_resp.status_code == 200, status_resp.text
    assert status_resp.json() == {"mensaje": "Estado actualizado", "is_active": True}

    # Nonexistent company returns 404 across mutations
    ghost_id = uuid.uuid4()
    assert (
        client.delete(f"/superadmin/empresas/{ghost_id}", headers=_superadmin_headers()).status_code
        == 404
    )


def test_superadmin_invalid_plan_is_atomic(client):
    """Invalid plan input must return 400 and leave the stored plan unchanged."""
    _, empresa_id, _, _ = _register_admin(client, "badplan")

    bad_resp = client.put(
        f"/superadmin/empresas/{empresa_id}/plan",
        json={"plan": "ultra_mega_invalido"},
        headers=_superadmin_headers(),
    )
    assert bad_resp.status_code == 400
    assert "Plan inválido" in bad_resp.json()["detail"]

    db = db_module.SessionLocal()
    try:
        emp = db.query(models.Empresa).filter(models.Empresa.id == empresa_id).one()
        assert emp.plan == models.PlanEmpresa.BASIC
    finally:
        db.close()
