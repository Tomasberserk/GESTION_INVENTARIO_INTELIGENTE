"""TDD tests for S3-4: centralized active-company validation via AuthTenancyFacade.

Covers:
- Active company allowed across all 5 intervened areas.
- Non-existent company -> HTTP 404 ("Empresa no encontrada").
- Inactive company (is_active=False) -> identical HTTP 404 ("Empresa no encontrada")
  preserving the anti-enumeration contract (ADR-006).
- At least one write operation per intervened module:
  * inventario (producto_service.crear_producto, reabastecer_producto)
  * pos_ventas (venta_service.registrar_venta)
  * soporte_crm (soporte.crear_ticket, solicitar_upgrade_pro)
  * agente_ia (AgentOrchestrator._ejecutar_pending_command)
  * JWT auth dependency (dependencies.get_current_user via /api/v1/me)
- Architectural guard: business modules use only `app.auth_tenancy.api.facade`
  and never import `app.auth_tenancy.internal`.
"""
import ast
import uuid
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app import database as db_module
from app import models
from app.auth_tenancy.api.facade import AuthTenancyFacade
from app.routers import soporte as soporte_router
from app.schemas.producto import ProductoCrear
from app.schemas.soporte import TicketCrear
from app.schemas.venta import DetalleVentaCrear, VentaCrear
from app.services import producto_service, venta_service
from app.services.agente.agent_orchestrator import AgentOrchestrator
from app.services.agente.session_store import InMemorySessionStore
from app.services.auth_service import crear_token_acceso

REPO_ROOT = Path(__file__).resolve().parents[2]


def _register_admin(client, suffix: str) -> tuple[dict[str, str], uuid.UUID, uuid.UUID, str]:
    email = f"s34_{suffix}_{uuid.uuid4().hex[:6]}@example.com"
    resp = client.post(
        "/api/v1/auth/registro-completo",
        json={
            "nombre_comercial": f"Tienda S34 {suffix}",
            "nit_o_cedula": f"904-{uuid.uuid4().hex[:8]}",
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


def test_business_modules_use_public_facade_only_and_never_import_auth_internals():
    """Intervened files must import AuthTenancyFacade, never app.auth_tenancy.internal."""
    intervened_files = [
        REPO_ROOT / "app" / "services" / "producto_service.py",
        REPO_ROOT / "app" / "services" / "venta_service.py",
        REPO_ROOT / "app" / "soporte_crm" / "internal" / "service.py",
        REPO_ROOT / "app" / "services" / "agente" / "agent_orchestrator.py",
        REPO_ROOT / "app" / "dependencies.py",
    ]
    no_direct_empresa_files = {
        REPO_ROOT / "app" / "services" / "producto_service.py",
        REPO_ROOT / "app" / "services" / "venta_service.py",
        REPO_ROOT / "app" / "soporte_crm" / "internal" / "service.py",
        REPO_ROOT / "app" / "services" / "agente" / "agent_orchestrator.py",
    }

    for file_path in intervened_files:
        source = file_path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(file_path))

        imports_public_facade = False
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                assert not node.module.startswith("app.auth_tenancy.internal"), (
                    f"{file_path.name} must not import internal module {node.module}"
                )
                if node.module == "app.auth_tenancy.api.facade":
                    if any(alias.name == "AuthTenancyFacade" for alias in node.names):
                        imports_public_facade = True
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith("app.auth_tenancy.internal"), (
                        f"{file_path.name} must not import internal module {alias.name}"
                    )

        assert imports_public_facade, (
            f"{file_path.name} must import AuthTenancyFacade from app.auth_tenancy.api.facade"
        )
        if file_path in no_direct_empresa_files:
            assert "models.Empresa" not in source, (
                f"{file_path.name} still queries models.Empresa directly"
            )


def test_inventario_write_enforces_active_company_via_facade_with_uniform_404(client):
    """producto_service.crear_producto allows active company and rejects missing/inactive with identical 404."""
    _, active_empresa_id, _, _ = _register_admin(client, "inv_active")
    _, inactive_empresa_id, _, _ = _register_admin(client, "inv_inactive")
    _deactivate_company(inactive_empresa_id)
    missing_empresa_id = uuid.uuid4()

    db = db_module.SessionLocal()
    try:
        # Active company -> allowed
        created = producto_service.crear_producto(
            ProductoCrear(
                empresa_id=active_empresa_id,
                nombre="Cafe Activo",
                codigo_barras=f"CB-ACT-{uuid.uuid4().hex[:6]}",
                precio_costo=Decimal("1000.00"),
                precio_venta=Decimal("1500.00"),
                cantidad_actual=Decimal("10.000"),
                unidad_medida="unidad",
            ),
            db=db,
        )
        assert created.empresa_id == active_empresa_id

        # Non-existent company -> 404
        with pytest.raises(HTTPException) as exc_missing:
            producto_service.crear_producto(
                ProductoCrear(
                    empresa_id=missing_empresa_id,
                    nombre="Cafe Inexistente",
                    codigo_barras=f"CB-MIS-{uuid.uuid4().hex[:6]}",
                    precio_costo=Decimal("1000.00"),
                    precio_venta=Decimal("1500.00"),
                    cantidad_actual=Decimal("10.000"),
                    unidad_medida="unidad",
                ),
                db=db,
            )

        # Inactive company -> identical 404
        with pytest.raises(HTTPException) as exc_inactive:
            producto_service.crear_producto(
                ProductoCrear(
                    empresa_id=inactive_empresa_id,
                    nombre="Cafe Inactivo",
                    codigo_barras=f"CB-INA-{uuid.uuid4().hex[:6]}",
                    precio_costo=Decimal("1000.00"),
                    precio_venta=Decimal("1500.00"),
                    cantidad_actual=Decimal("10.000"),
                    unidad_medida="unidad",
                ),
                db=db,
            )

        assert exc_missing.value.status_code == 404
        assert exc_inactive.value.status_code == 404
        assert exc_missing.value.detail == exc_inactive.value.detail == "Empresa no encontrada"
    finally:
        db.close()


def test_pos_ventas_write_enforces_active_company_via_facade_with_uniform_404(client):
    """venta_service.registrar_venta allows active company and rejects missing/inactive with identical 404."""
    headers, active_empresa_id, active_user_id, _ = _register_admin(client, "pos_active")
    _, inactive_empresa_id, inactive_user_id, _ = _register_admin(client, "pos_inactive")

    prod_resp = client.post(
        "/api/v1/productos",
        json={
            "nombre": "Panela POS",
            "codigo_barras": f"CB-POS-{uuid.uuid4().hex[:6]}",
            "precio_costo": 2000.0,
            "precio_venta": 3000.0,
            "cantidad_actual": 10.0,
            "unidad_medida": "unidad",
        },
        headers=headers,
    )
    assert prod_resp.status_code == 201
    prod_id = uuid.UUID(prod_resp.json()["id"])

    _deactivate_company(inactive_empresa_id)
    missing_empresa_id = uuid.uuid4()

    db = db_module.SessionLocal()
    try:
        active_user = db.query(models.Usuario).filter(models.Usuario.id == active_user_id).one()
        inactive_user = db.query(models.Usuario).filter(models.Usuario.id == inactive_user_id).one()
        missing_user = SimpleNamespace(
            id=uuid.uuid4(),
            empresa_id=missing_empresa_id,
            nombre="Ghost",
            email="ghost@example.com",
        )

        # Active company -> allowed
        resumen = venta_service.registrar_venta(
            empresa_id=active_empresa_id,
            data=VentaCrear(detalles=[DetalleVentaCrear(producto_id=prod_id, cantidad=Decimal("1.0"))]),
            current_user=active_user,
            db=db,
        )
        assert resumen.total == 3000.0

        # Non-existent company -> 404 and zero ventas persisted
        with pytest.raises(HTTPException) as exc_missing:
            venta_service.registrar_venta(
                empresa_id=missing_empresa_id,
                data=VentaCrear(detalles=[DetalleVentaCrear(producto_id=prod_id, cantidad=Decimal("1.0"))]),
                current_user=missing_user,
                db=db,
            )

        # Inactive company -> identical 404 and zero ventas persisted
        with pytest.raises(HTTPException) as exc_inactive:
            venta_service.registrar_venta(
                empresa_id=inactive_empresa_id,
                data=VentaCrear(detalles=[DetalleVentaCrear(producto_id=prod_id, cantidad=Decimal("1.0"))]),
                current_user=inactive_user,
                db=db,
            )

        assert exc_missing.value.status_code == 404
        assert exc_inactive.value.status_code == 404
        assert exc_missing.value.detail == exc_inactive.value.detail == "Empresa no encontrada"

        assert (
            db.query(models.Venta).filter(models.Venta.empresa_id == missing_empresa_id).count()
            == 0
        )
        assert (
            db.query(models.Venta).filter(models.Venta.empresa_id == inactive_empresa_id).count()
            == 0
        )
    finally:
        db.close()


def test_soporte_writes_enforce_active_company_via_facade_with_uniform_404(client):
    """soporte crear_ticket & solicitar_upgrade_pro allow active company and reject missing/inactive with 404."""
    _, active_empresa_id, active_user_id, _ = _register_admin(client, "sop_active")
    _, inactive_empresa_id, inactive_user_id, _ = _register_admin(client, "sop_inactive")
    _deactivate_company(inactive_empresa_id)
    missing_empresa_id = uuid.uuid4()

    db = db_module.SessionLocal()
    try:
        active_user = db.query(models.Usuario).filter(models.Usuario.id == active_user_id).one()
        inactive_user = db.query(models.Usuario).filter(models.Usuario.id == inactive_user_id).one()
        missing_user = SimpleNamespace(
            id=uuid.uuid4(),
            empresa_id=missing_empresa_id,
            email="ghost_soporte@example.com",
        )

        # Active company -> allowed (crear_ticket + solicitar_upgrade_pro)
        ticket = soporte_router.crear_ticket(
            data=TicketCrear(asunto="Consulta activa", mensaje="Todo bien"),
            db=db,
            current_user=active_user,
        )
        assert ticket.empresa_id == active_empresa_id

        upgrade_res = soporte_router.solicitar_upgrade_pro(db=db, current_user=active_user)
        assert "ticket_id" in upgrade_res

        # Non-existent company -> 404 on crear_ticket
        with pytest.raises(HTTPException) as exc_missing:
            soporte_router.crear_ticket(
                data=TicketCrear(asunto="Ghost", mensaje="No debe crearse"),
                db=db,
                current_user=missing_user,
            )

        # Inactive company -> identical 404 on crear_ticket and solicitar_upgrade_pro
        with pytest.raises(HTTPException) as exc_inactive:
            soporte_router.crear_ticket(
                data=TicketCrear(asunto="Inactivo", mensaje="No debe crearse"),
                db=db,
                current_user=inactive_user,
            )
        with pytest.raises(HTTPException) as exc_inactive_upgrade:
            soporte_router.solicitar_upgrade_pro(db=db, current_user=inactive_user)

        assert exc_missing.value.status_code == 404
        assert exc_inactive.value.status_code == 404
        assert exc_inactive_upgrade.value.status_code == 404
        assert (
            exc_missing.value.detail
            == exc_inactive.value.detail
            == exc_inactive_upgrade.value.detail
            == "Empresa no encontrada"
        )
        assert (
            db.query(models.SoporteTicket)
            .filter(models.SoporteTicket.empresa_id.in_([missing_empresa_id, inactive_empresa_id]))
            .count()
            == 0
        )
    finally:
        db.close()


@pytest.mark.asyncio
async def test_agente_orchestrator_write_enforces_active_company_via_facade_with_uniform_404(client):
    """AgentOrchestrator._ejecutar_pending_command allows active company and rejects missing/inactive with 404."""
    _, active_empresa_id, active_user_id, _ = _register_admin(client, "ag_active")
    _, inactive_empresa_id, inactive_user_id, _ = _register_admin(client, "ag_inactive")
    _deactivate_company(inactive_empresa_id)
    missing_empresa_id = uuid.uuid4()

    orchestrator = AgentOrchestrator(session_store=InMemorySessionStore())

    def _build_session(cmd_suffix: str) -> dict:
        return {
            "pending_command": {
                "command_id": f"cmd-s34-{cmd_suffix}-{uuid.uuid4().hex[:6]}",
                "action": "crear_producto",
                "payload": {
                    "nombre": f"Producto Agente {cmd_suffix}",
                    "precio_costo": 1000,
                    "precio_venta": 1800,
                    "cantidad_actual": 5,
                    "unidad_medida": "unidad",
                },
            }
        }

    db = db_module.SessionLocal()
    try:
        active_user = db.query(models.Usuario).filter(models.Usuario.id == active_user_id).one()
        inactive_user = db.query(models.Usuario).filter(models.Usuario.id == inactive_user_id).one()
        missing_user = SimpleNamespace(
            id=uuid.uuid4(),
            empresa_id=missing_empresa_id,
            email="ghost_agente@example.com",
            nombre="Ghost Agente",
            rol=models.RolUsuario.ADMIN,
        )

        # Active company -> executes command and persists AgentCommand
        ok_result = await orchestrator._ejecutar_pending_command(
            session=_build_session("ok"),
            conv_id=f"conv-ok-{uuid.uuid4().hex[:6]}",
            current_user=active_user,
            db=db,
        )
        assert ok_result["estado"] == "EXECUTED"

        # Non-existent company -> 404 and zero AgentCommand persisted
        with pytest.raises(HTTPException) as exc_missing:
            await orchestrator._ejecutar_pending_command(
                session=_build_session("missing"),
                conv_id=f"conv-mis-{uuid.uuid4().hex[:6]}",
                current_user=missing_user,
                db=db,
            )

        # Inactive company -> identical 404 and zero AgentCommand persisted
        with pytest.raises(HTTPException) as exc_inactive:
            await orchestrator._ejecutar_pending_command(
                session=_build_session("inactive"),
                conv_id=f"conv-ina-{uuid.uuid4().hex[:6]}",
                current_user=inactive_user,
                db=db,
            )

        assert exc_missing.value.status_code == 404
        assert exc_inactive.value.status_code == 404
        assert exc_missing.value.detail == exc_inactive.value.detail == "Empresa no encontrada"
        assert (
            db.query(models.AgentCommand)
            .filter(models.AgentCommand.empresa_id.in_([missing_empresa_id, inactive_empresa_id]))
            .count()
            == 0
        )
    finally:
        db.close()


def test_dependencies_get_current_user_returns_uniform_404_for_inactive_and_missing_company(client):
    """get_current_user must enforce AuthTenancyFacade with identical HTTP 404 for inactive/missing company."""
    headers_active, _, _, _ = _register_admin(client, "dep_active")
    headers_inactive, inactive_empresa_id, _, _ = _register_admin(client, "dep_inactive")

    # Active company -> 200 OK
    assert client.get("/api/v1/me", headers=headers_active).status_code == 200

    # Deactivate company -> HTTP 404 (not 403, anti-enumeration)
    _deactivate_company(inactive_empresa_id)
    resp_inactive = client.get("/api/v1/me", headers=headers_inactive)

    # User pointing to a non-existent empresa_id (simulated without physical FK) -> identical HTTP 404
    orphan_empresa_id = uuid.uuid4()
    orphan_user_id = uuid.uuid4()
    db = db_module.SessionLocal()
    try:
        orphan_user = models.Usuario(
            id=orphan_user_id,
            email=f"orphan_{orphan_user_id.hex[:6]}@example.com",
            hashed_password="not-used-in-jwt-check",
            empresa_id=orphan_empresa_id,
            rol=models.RolUsuario.ADMIN,
            is_active=True,
        )
        db.add(orphan_user)
        db.commit()
    finally:
        db.close()

    token_missing = crear_token_acceso(
        data={
            "sub": str(orphan_user_id),
            "empresa_id": str(orphan_empresa_id),
            "rol": "admin",
        }
    )
    resp_missing = client.get(
        "/api/v1/me", headers={"Authorization": f"Bearer {token_missing}"}
    )

    assert resp_inactive.status_code == 404
    assert resp_missing.status_code == 404
    payload_inactive = {k: v for k, v in resp_inactive.json().items() if k != "correlationId"}
    payload_missing = {k: v for k, v in resp_missing.json().items() if k != "correlationId"}
    assert payload_inactive == payload_missing
    assert payload_inactive["detail"] == "Empresa no encontrada"

    # Sanity check direct facade call matches the exact same contract
    db = db_module.SessionLocal()
    try:
        with pytest.raises(HTTPException) as f_exc:
            AuthTenancyFacade.ensure_active_company(empresa_id=inactive_empresa_id, db=db)
        assert f_exc.value.status_code == 404
        assert f_exc.value.detail == "Empresa no encontrada"
    finally:
        db.close()
