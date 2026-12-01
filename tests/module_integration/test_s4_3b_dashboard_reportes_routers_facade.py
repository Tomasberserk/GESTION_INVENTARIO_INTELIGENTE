"""TDD architectural and behavioral tests for S4-3B (dashboard & reportes facade)."""
import ast
import uuid
from dataclasses import FrozenInstanceError, is_dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from io import BytesIO
from pathlib import Path

import pytest
from fastapi import HTTPException
from openpyxl import load_workbook

from app import database as db_module
from app import models
from app.reportes_analytics.api import ReportesFacade

REPO_ROOT = Path(__file__).resolve().parents[2]
COLOMBIA_TZ = timezone(timedelta(hours=-5))
EXPECTED_HEADERS = [
    "ID Venta",
    "Fecha",
    "Producto",
    "Cantidad",
    "Precio Unitario",
    "Subtotal",
    "Total Venta",
]
EXCEL_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _register_admin(client, suffix: str) -> tuple[dict[str, str], uuid.UUID, uuid.UUID]:
    email = f"s43b_{suffix}_{uuid.uuid4().hex[:6]}@example.com"
    resp = client.post(
        "/api/v1/auth/registro-completo",
        json={
            "nombre_comercial": f"Tienda S43B {suffix}",
            "nit_o_cedula": f"944-{uuid.uuid4().hex[:8]}",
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
    )


def _create_product(
    client,
    headers: dict[str, str],
    *,
    nombre: str,
    codigo: str,
    precio_costo: float = 2000.0,
    precio_venta: float = 5000.0,
    cantidad_actual: float = 20.0,
    fecha_vencimiento: str | None = None,
) -> uuid.UUID:
    body = {
        "nombre": nombre,
        "codigo_barras": codigo,
        "precio_costo": precio_costo,
        "precio_venta": precio_venta,
        "cantidad_actual": cantidad_actual,
        "unidad_medida": "unidad",
    }
    if fecha_vencimiento is not None:
        body["fecha_vencimiento"] = fecha_vencimiento
    resp = client.post("/api/v1/productos", json=body, headers=headers)
    assert resp.status_code == 201, resp.text
    return uuid.UUID(resp.json()["id"])


def _insert_sale_at(
    empresa_id: uuid.UUID,
    usuario_id: uuid.UUID,
    producto_id: uuid.UUID,
    *,
    fecha_venta: datetime,
    producto_nombre_snapshot: str,
    cantidad: Decimal = Decimal("1.000"),
    precio_unitario: Decimal = Decimal("5000.00"),
) -> uuid.UUID:
    subtotal = cantidad * precio_unitario
    db = db_module.SessionLocal()
    try:
        venta = models.Venta(
            empresa_id=empresa_id,
            usuario_id=usuario_id,
            fecha_venta=fecha_venta.astimezone(timezone.utc),
            total=subtotal,
            vendedor_nombre_snapshot="Admin S43B",
            is_active=True,
        )
        db.add(venta)
        db.flush()
        detalle = models.DetalleVenta(
            venta_id=venta.id,
            producto_id=producto_id,
            cantidad=cantidad,
            precio_unitario=precio_unitario,
            subtotal=subtotal,
            producto_nombre_snapshot=producto_nombre_snapshot,
            producto_codigo_snapshot="COD-S43B",
            producto_unidad_snapshot="unidad",
        )
        db.add(detalle)
        db.commit()
        return venta.id
    finally:
        db.close()


def _extract_sale_ids_from_xlsx(content: bytes) -> list[str]:
    wb = load_workbook(BytesIO(content), data_only=True)
    ws = wb.active
    return [str(ws.cell(row=row_idx, column=1).value) for row_idx in range(2, ws.max_row + 1)]


# =============================================================================
# 1. Architectural AST Guard & Frozen DTO Contract
# =============================================================================


def test_dashboard_and_reportes_routers_use_only_public_facade_and_no_forbidden_imports():
    """dashboard.py and reportes.py must delegate to ReportesFacade without ORM/OpenPyXL/services."""
    router_paths = [
        REPO_ROOT / "app" / "routers" / "dashboard.py",
        REPO_ROOT / "app" / "routers" / "reportes.py",
    ]
    forbidden_db_methods = {"query", "add", "commit", "delete", "flush", "execute"}

    for router_path in router_paths:
        source = router_path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(router_path))
        imports_reportes_facade = False

        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                mod = node.module
                assert mod != "app.models" and not mod.startswith("app.models."), (
                    f"{router_path.name} must not import {mod}"
                )
                assert not mod.startswith("app.services"), (
                    f"{router_path.name} must not import {mod}"
                )
                assert ".internal" not in mod, (
                    f"{router_path.name} must not import internal module {mod}"
                )
                assert mod != "openpyxl" and not mod.startswith("openpyxl."), (
                    f"{router_path.name} must not import {mod}"
                )
                if mod == "sqlalchemy" or mod.startswith("sqlalchemy."):
                    assert mod == "sqlalchemy.orm" and [a.name for a in node.names] == ["Session"], (
                        f"{router_path.name} may only import Session from sqlalchemy.orm, not {mod}"
                    )
                if mod == "app":
                    for alias in node.names:
                        assert alias.name != "models", f"{router_path.name} must not import models"
                if mod in {"app.reportes_analytics.api", "app.reportes_analytics.api.facade"}:
                    if any(alias.name == "ReportesFacade" for alias in node.names):
                        imports_reportes_facade = True
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    name = alias.name
                    assert name != "app.models" and not name.startswith("app.models."), (
                        f"{router_path.name} must not import {name}"
                    )
                    assert not name.startswith("app.services"), (
                        f"{router_path.name} must not import {name}"
                    )
                    assert ".internal" not in name, (
                        f"{router_path.name} must not import internal module {name}"
                    )
                    assert name != "openpyxl" and not name.startswith("openpyxl."), (
                        f"{router_path.name} must not import {name}"
                    )
                    assert name != "sqlalchemy" and not name.startswith("sqlalchemy."), (
                        f"{router_path.name} must not import {name}"
                    )
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                if isinstance(node.func.value, ast.Name) and node.func.value.id == "db":
                    assert node.func.attr not in forbidden_db_methods, (
                        f"{router_path.name} must not call db.{node.func.attr}()"
                    )

        assert imports_reportes_facade, f"{router_path.name} must import ReportesFacade"


def test_reportes_facade_exposes_required_methods_and_returns_frozen_dtos(client):
    """ReportesFacade must expose dashboard, financial, and excel methods returning frozen DTOs."""
    for method in ("construir_dashboard", "obtener_resumen_financiero", "exportar_ventas_excel"):
        assert hasattr(ReportesFacade, method), f"ReportesFacade missing {method}()"

    headers, empresa_id, _ = _register_admin(client, "dtos")
    exp_date = (datetime.now(COLOMBIA_TZ).date() + timedelta(days=5)).isoformat()
    prod_id = _create_product(
        client,
        headers,
        nombre="Queso Campesino",
        codigo="7703000111222",
        precio_costo=3000.0,
        precio_venta=5000.0,
        cantidad_actual=4.0,
        fecha_vencimiento=exp_date,
    )
    sale_resp = client.post(
        f"/api/v1/ventas/{empresa_id}",
        json={"detalles": [{"producto_id": str(prod_id), "cantidad": 1.0}]},
        headers=headers,
    )
    assert sale_resp.status_code == 201, sale_resp.text

    db = db_module.SessionLocal()
    try:
        dash_dto = ReportesFacade.construir_dashboard(
            empresa_id=empresa_id,
            current_empresa_id=empresa_id,
            db=db,
        )
        assert is_dataclass(dash_dto)
        assert isinstance(dash_dto.stock_bajo, tuple) and len(dash_dto.stock_bajo) == 1
        assert isinstance(dash_dto.top_productos, tuple) and len(dash_dto.top_productos) == 1
        assert isinstance(dash_dto.alertas_vencimiento, tuple) and len(dash_dto.alertas_vencimiento) == 1
        with pytest.raises(FrozenInstanceError):
            dash_dto.ventas_hoy = 99
        with pytest.raises(FrozenInstanceError):
            dash_dto.stock_bajo[0].nombre = "Mutado"
        with pytest.raises(FrozenInstanceError):
            dash_dto.top_productos[0].nombre = "Mutado"
        with pytest.raises(FrozenInstanceError):
            dash_dto.alertas_vencimiento[0].nombre = "Mutado"

        fin_dto = ReportesFacade.obtener_resumen_financiero(
            empresa_id=empresa_id,
            current_empresa_id=empresa_id,
            db=db,
        )
        assert is_dataclass(fin_dto)
        with pytest.raises(FrozenInstanceError):
            fin_dto.ganancia_neta = 0.0

        excel_dto = ReportesFacade.exportar_ventas_excel(
            empresa_id=empresa_id,
            current_empresa_id=empresa_id,
            db=db,
        )
        assert is_dataclass(excel_dto)
        assert isinstance(excel_dto.content, bytes) and len(excel_dto.content) > 0
        assert excel_dto.filename == f"ventas_{empresa_id}.xlsx"
        assert excel_dto.media_type == EXCEL_MEDIA_TYPE
        with pytest.raises(FrozenInstanceError):
            excel_dto.filename = "otro.xlsx"
    finally:
        db.close()


# =============================================================================
# 2. Multi-Tenant Isolation & Empty States
# =============================================================================


def test_multitenant_isolation_returns_403_across_dashboard_financial_and_excel(client):
    """Foreign company requests must fail with 403 'Acceso no autorizado' across all endpoints."""
    _, empresa_a, _ = _register_admin(client, "iso_a")
    headers_b, empresa_b, _ = _register_admin(client, "iso_b")

    for url in (
        f"/api/v1/dashboard/{empresa_a}",
        f"/api/v1/reportes/financieros/{empresa_a}",
        f"/api/v1/reportes/ventas/excel/{empresa_a}",
        f"/api/v1/reportes/ventas/excel/{empresa_a}?periodo=dia&fecha=2026-03-18",
    ):
        resp = client.get(url, headers=headers_b)
        assert resp.status_code == 403, f"Expected 403 for {url}, got {resp.status_code}"
        assert resp.json()["detail"] == "Acceso no autorizado"

    db = db_module.SessionLocal()
    try:
        for call in (
            lambda: ReportesFacade.construir_dashboard(empresa_a, empresa_b, db),
            lambda: ReportesFacade.obtener_resumen_financiero(empresa_a, empresa_b, db),
            lambda: ReportesFacade.exportar_ventas_excel(empresa_a, empresa_b, db),
        ):
            with pytest.raises(HTTPException) as exc_info:
                call()
            assert exc_info.value.status_code == 403
            assert exc_info.value.detail == "Acceso no autorizado"
    finally:
        db.close()


def test_empty_states_return_safe_zeros_empty_lists_and_valid_empty_workbook(client):
    """Empty tenant must get safe zeros, empty lists, None trial when unset, and header-only xlsx."""
    headers, empresa_id, _ = _register_admin(client, "empty")

    db = db_module.SessionLocal()
    try:
        emp = db.query(models.Empresa).filter(models.Empresa.id == empresa_id).one()
        emp.trial_expires_at = None
        db.commit()
    finally:
        db.close()

    dash = client.get(f"/api/v1/dashboard/{empresa_id}", headers=headers)
    assert dash.status_code == 200, dash.text
    assert dash.json() == {
        "ventas_hoy": 0,
        "ingresos_hoy": 0.0,
        "total_productos": 0,
        "stock_bajo": [],
        "top_productos": [],
        "alertas_vencimiento": [],
        "dias_trial_restantes": None,
        "plan": "basic",
    }

    fin = client.get(f"/api/v1/reportes/financieros/{empresa_id}", headers=headers)
    assert fin.status_code == 200, fin.text
    assert fin.json() == {
        "inversion_activa": 0.0,
        "ingresos_totales": 0.0,
        "cogs_total": 0.0,
        "ganancia_neta": 0.0,
        "costo_reposicion_bajo_stock": 0.0,
        "costo_reposicion_total_sugerido": 0.0,
    }

    excel = client.get(f"/api/v1/reportes/ventas/excel/{empresa_id}", headers=headers)
    assert excel.status_code == 200, excel.text
    wb = load_workbook(BytesIO(excel.content), data_only=True)
    ws = wb.active
    assert ws.title == "Ventas"
    assert [ws.cell(row=1, column=i).value for i in range(1, 8)] == EXPECTED_HEADERS
    assert ws.max_row == 1


# =============================================================================
# 3. Excel Filtering: dia / semana / mes / anio, Midnight Boundary & Validation
# =============================================================================


def test_excel_export_filters_dia_semana_mes_anio_with_fixed_reference_date(client):
    """Verify exact [inicio, fin) filtering for dia, semana (Mon..next Mon), mes, anio and 422 errors."""
    headers, empresa_id, usuario_id = _register_admin(client, "periods")
    prod_id = _create_product(
        client,
        headers,
        nombre="Arroz Supremo",
        codigo="7704000111222",
    )

    # Reference date: Wednesday 2026-03-18 in America/Bogota (UTC-5)
    # Week: [2026-03-16 00:00, 2026-03-23 00:00)
    # Month: [2026-03-01 00:00, 2026-04-01 00:00)
    # Year: [2026-01-01 00:00, 2027-01-01 00:00)
    s_prev_year = _insert_sale_at(
        empresa_id, usuario_id, prod_id,
        fecha_venta=datetime(2025, 12, 31, 23, 30, 0, tzinfo=COLOMBIA_TZ),
        producto_nombre_snapshot="Venta 2025",
    )
    s_feb = _insert_sale_at(
        empresa_id, usuario_id, prod_id,
        fecha_venta=datetime(2026, 2, 15, 10, 0, 0, tzinfo=COLOMBIA_TZ),
        producto_nombre_snapshot="Venta Feb",
    )
    s_mar_early = _insert_sale_at(
        empresa_id, usuario_id, prod_id,
        fecha_venta=datetime(2026, 3, 10, 10, 0, 0, tzinfo=COLOMBIA_TZ),
        producto_nombre_snapshot="Venta Mar Temprano",
    )
    s_mon_start = _insert_sale_at(
        empresa_id, usuario_id, prod_id,
        fecha_venta=datetime(2026, 3, 16, 0, 0, 0, tzinfo=COLOMBIA_TZ),
        producto_nombre_snapshot="Venta Lunes Inicio",
    )
    s_wed_ref = _insert_sale_at(
        empresa_id, usuario_id, prod_id,
        fecha_venta=datetime(2026, 3, 18, 14, 0, 0, tzinfo=COLOMBIA_TZ),
        producto_nombre_snapshot="Venta Miercoles Ref",
    )
    s_sun_end = _insert_sale_at(
        empresa_id, usuario_id, prod_id,
        fecha_venta=datetime(2026, 3, 22, 23, 59, 59, tzinfo=COLOMBIA_TZ),
        producto_nombre_snapshot="Venta Domingo Fin",
    )
    s_next_mon = _insert_sale_at(
        empresa_id, usuario_id, prod_id,
        fecha_venta=datetime(2026, 3, 23, 0, 0, 0, tzinfo=COLOMBIA_TZ),
        producto_nombre_snapshot="Venta Siguiente Lunes",
    )
    s_apr_start = _insert_sale_at(
        empresa_id, usuario_id, prod_id,
        fecha_venta=datetime(2026, 4, 1, 0, 0, 0, tzinfo=COLOMBIA_TZ),
        producto_nombre_snapshot="Venta Abril Inicio",
    )
    s_next_year = _insert_sale_at(
        empresa_id, usuario_id, prod_id,
        fecha_venta=datetime(2027, 1, 1, 0, 0, 0, tzinfo=COLOMBIA_TZ),
        producto_nombre_snapshot="Venta 2027 Inicio",
    )

    def _ids_for(periodo: str) -> set[str]:
        resp = client.get(
            f"/api/v1/reportes/ventas/excel/{empresa_id}",
            params={"periodo": periodo, "fecha": "2026-03-18"},
            headers=headers,
        )
        assert resp.status_code == 200, resp.text
        return set(_extract_sale_ids_from_xlsx(resp.content))

    assert _ids_for("dia") == {str(s_wed_ref)}
    assert _ids_for("semana") == {str(s_mon_start), str(s_wed_ref), str(s_sun_end)}
    assert _ids_for("mes") == {
        str(s_mar_early),
        str(s_mon_start),
        str(s_wed_ref),
        str(s_sun_end),
        str(s_next_mon),
    }
    assert _ids_for("anio") == {
        str(s_feb),
        str(s_mar_early),
        str(s_mon_start),
        str(s_wed_ref),
        str(s_sun_end),
        str(s_next_mon),
        str(s_apr_start),
    }
    assert str(s_prev_year) not in _ids_for("anio")
    assert str(s_next_year) not in _ids_for("anio")

    # Invalid query params must return FastAPI 422
    assert (
        client.get(
            f"/api/v1/reportes/ventas/excel/{empresa_id}",
            params={"periodo": "trimestre", "fecha": "2026-03-18"},
            headers=headers,
        ).status_code
        == 422
    )
    assert (
        client.get(
            f"/api/v1/reportes/ventas/excel/{empresa_id}",
            params={"periodo": "dia", "fecha": "2026-13-45"},
            headers=headers,
        ).status_code
        == 422
    )
    assert (
        client.get(
            f"/api/v1/reportes/ventas/excel/{empresa_id}",
            params={"periodo": "dia", "fecha": "18-03-2026"},
            headers=headers,
        ).status_code
        == 422
    )


def test_excel_export_colombia_midnight_boundary_has_zero_duplication(client):
    """Sales at 23:59:59-05:00 and 00:00:00-05:00 must fall on distinct days with zero overlap."""
    headers, empresa_id, usuario_id = _register_admin(client, "midnight")
    prod_id = _create_product(
        client,
        headers,
        nombre="Panela Nocturna",
        codigo="7705000111222",
    )

    # 2026-06-15 23:59:59-05:00 == 2026-06-16 04:59:59 UTC (already next day in UTC, still June 15 in Bogota!)
    sale_day1 = _insert_sale_at(
        empresa_id,
        usuario_id,
        prod_id,
        fecha_venta=datetime(2026, 6, 15, 23, 59, 59, tzinfo=COLOMBIA_TZ),
        producto_nombre_snapshot="Antes Medianoche Colombia",
    )
    # 2026-06-16 00:00:00-05:00 == 2026-06-16 05:00:00 UTC (exact start of June 16 in Bogota)
    sale_day2 = _insert_sale_at(
        empresa_id,
        usuario_id,
        prod_id,
        fecha_venta=datetime(2026, 6, 16, 0, 0, 0, tzinfo=COLOMBIA_TZ),
        producto_nombre_snapshot="Exacto Medianoche Colombia",
    )

    resp_d1 = client.get(
        f"/api/v1/reportes/ventas/excel/{empresa_id}",
        params={"periodo": "dia", "fecha": "2026-06-15"},
        headers=headers,
    )
    resp_d2 = client.get(
        f"/api/v1/reportes/ventas/excel/{empresa_id}",
        params={"periodo": "dia", "fecha": "2026-06-16"},
        headers=headers,
    )
    assert resp_d1.status_code == 200, resp_d1.text
    assert resp_d2.status_code == 200, resp_d2.text

    ids_d1 = set(_extract_sale_ids_from_xlsx(resp_d1.content))
    ids_d2 = set(_extract_sale_ids_from_xlsx(resp_d2.content))

    assert ids_d1 == {str(sale_day1)}
    assert ids_d2 == {str(sale_day2)}
    assert ids_d1.isdisjoint(ids_d2)


# =============================================================================
# 4. Snapshot Preservation, Workbook Structure & Business Calculations
# =============================================================================


def test_excel_export_preserves_snapshot_after_rename_and_deactivation_with_valid_workbook(client):
    """Exported workbook must preserve historical snapshot name, styling, headers, filename, and 0 disk files."""
    headers, empresa_id, _ = _register_admin(client, "snap")
    prod_id = _create_product(
        client,
        headers,
        nombre="Arepa Boyacense Original",
        codigo="7706000111222",
        precio_costo=1500.0,
        precio_venta=3500.0,
        cantidad_actual=10.0,
    )

    sale_resp = client.post(
        f"/api/v1/ventas/{empresa_id}",
        json={"detalles": [{"producto_id": str(prod_id), "cantidad": 2.0}]},
        headers=headers,
    )
    assert sale_resp.status_code == 201, sale_resp.text

    # Rename and then deactivate product
    upd = client.put(
        f"/api/v1/productos/{prod_id}",
        json={"nombre": "Arepa Renombrada Viva"},
        headers=headers,
    )
    assert upd.status_code == 200, upd.text
    delete_resp = client.delete(f"/api/v1/productos/{prod_id}", headers=headers)
    assert delete_resp.status_code == 200, delete_resp.text

    xlsx_before = set(REPO_ROOT.glob("*.xlsx"))
    resp = client.get(f"/api/v1/reportes/ventas/excel/{empresa_id}", headers=headers)
    xlsx_after = set(REPO_ROOT.glob("*.xlsx"))

    assert resp.status_code == 200, resp.text
    assert xlsx_after == xlsx_before, "Excel export must never persist .xlsx files on disk"
    assert resp.headers["content-type"].startswith(EXCEL_MEDIA_TYPE)
    assert resp.headers["content-disposition"] == f"attachment; filename=ventas_{empresa_id}.xlsx"

    wb = load_workbook(BytesIO(resp.content), data_only=True)
    ws = wb.active
    assert ws.title == "Ventas"
    assert [ws.cell(row=1, column=i).value for i in range(1, 8)] == EXPECTED_HEADERS
    assert ws["A1"].font.bold is True
    assert ws["A1"].fill.fgColor.rgb.endswith("A78BFA")
    assert ws["A1"].alignment.horizontal == "center"
    assert ws["C2"].value == "Arepa Boyacense Original"
    assert float(ws["D2"].value) == 2.0
    assert float(ws["E2"].value) == 3500.0
    assert float(ws["F2"].value) == 7000.0
    assert float(ws["G2"].value) == 7000.0


def test_dashboard_and_financial_summary_preserve_live_business_calculations(client):
    """Dashboard metrics and financial summary (including live COGS) must preserve exact math."""
    headers, empresa_id, _ = _register_admin(client, "calc")
    exp_date = (datetime.now(COLOMBIA_TZ).date() + timedelta(days=7)).isoformat()
    prod_id = _create_product(
        client,
        headers,
        nombre="Leche Entera 1L",
        codigo="7707000111222",
        precio_costo=2000.0,
        precio_venta=5000.0,
        cantidad_actual=5.0,
        fecha_vencimiento=exp_date,
    )

    # Sell 2 units -> remaining stock = 3 (<=5 low stock), revenue = 10000, COGS = 4000
    sale_resp = client.post(
        f"/api/v1/ventas/{empresa_id}",
        json={"detalles": [{"producto_id": str(prod_id), "cantidad": 2.0}]},
        headers=headers,
    )
    assert sale_resp.status_code == 201, sale_resp.text

    dash = client.get(f"/api/v1/dashboard/{empresa_id}", headers=headers)
    assert dash.status_code == 200, dash.text
    dash_data = dash.json()
    assert dash_data["ventas_hoy"] == 1
    assert dash_data["ingresos_hoy"] == 10000.0
    assert dash_data["total_productos"] == 1
    assert len(dash_data["stock_bajo"]) == 1
    assert dash_data["stock_bajo"][0]["cantidad"] == 3.0
    assert dash_data["top_productos"] == [{"nombre": "Leche Entera 1L", "total_vendido": 2.0}]
    assert len(dash_data["alertas_vencimiento"]) == 1
    assert dash_data["alertas_vencimiento"][0]["dias_restantes"] == 7
    assert dash_data["plan"] == "basic"
    assert isinstance(dash_data["dias_trial_restantes"], int) and dash_data["dias_trial_restantes"] >= 13

    fin = client.get(f"/api/v1/reportes/financieros/{empresa_id}", headers=headers)
    assert fin.status_code == 200, fin.text
    assert fin.json() == {
        "inversion_activa": 6000.0,          # 3 * 2000
        "ingresos_totales": 10000.0,         # 2 * 5000
        "cogs_total": 4000.0,                # 2 * 2000
        "ganancia_neta": 6000.0,             # 10000 - 4000
        "costo_reposicion_bajo_stock": 24000.0,  # (15 - 3) * 2000
        "costo_reposicion_total_sugerido": 28000.0,  # 4000 + 24000
    }


def test_default_excel_export_without_periodo_keeps_last_30_days_window(client):
    """Omitting periodo must keep the historical last-30-days window."""
    headers, empresa_id, usuario_id = _register_admin(client, "default30")
    prod_id = _create_product(
        client,
        headers,
        nombre="Cafe Tradicional",
        codigo="7708000111222",
    )

    now_utc = datetime.now(timezone.utc)
    recent_id = _insert_sale_at(
        empresa_id,
        usuario_id,
        prod_id,
        fecha_venta=now_utc - timedelta(days=5),
        producto_nombre_snapshot="Venta Reciente 5d",
    )
    old_id = _insert_sale_at(
        empresa_id,
        usuario_id,
        prod_id,
        fecha_venta=now_utc - timedelta(days=45),
        producto_nombre_snapshot="Venta Antigua 45d",
    )

    resp = client.get(f"/api/v1/reportes/ventas/excel/{empresa_id}", headers=headers)
    assert resp.status_code == 200, resp.text
    ids = set(_extract_sale_ids_from_xlsx(resp.content))
    assert str(recent_id) in ids
    assert str(old_id) not in ids
