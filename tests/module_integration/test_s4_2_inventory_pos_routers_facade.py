"""TDD tests for S4-2: migrating productos and ventas routers to InventarioFacade and VentasFacade.

Covers:
- AST guard on productos.py and ventas.py: zero app.services imports, zero *.internal imports,
  zero direct ORM queries, exclusive usage of InventarioFacade / VentasFacade.
- AST guard on pos_ventas/internal/service.py and inventario/internal/service.py:
  zero reverse delegation to app.services.
- Public immutable DTO contracts on InventarioFacade and VentasFacade (no ORM leaks).
- Main product CRUD, restock (reabastecer), soft-delete, and tenant isolation.
- Atomic POS checkout with stock deduction, deterministic lock ordering, and 422 insufficient stock.
- Sales history and daily activity preserving snapshots after product rename or deactivation,
  plus cross-tenant isolation and 404 active-company enforcement.
"""
import ast
import uuid
from dataclasses import FrozenInstanceError, is_dataclass
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app import database as db_module
from app import models
from app.auth_tenancy.api.facade import AuthTenancyFacade
from app.inventario.api import InventarioFacade, StockDeductionResultDTO
from app.pos_ventas.api import VentasFacade
from app.schemas.venta import DetalleVentaCrear, VentaCrear

REPO_ROOT = Path(__file__).resolve().parents[2]


def _register_admin(client, suffix: str) -> tuple[dict[str, str], uuid.UUID, uuid.UUID]:
    resp = client.post(
        "/api/v1/auth/registro-completo",
        json={
            "nombre_comercial": f"Tienda S42 {suffix}",
            "nit_o_cedula": f"942-{uuid.uuid4().hex[:8]}",
            "email": f"admin_s42_{suffix}_{uuid.uuid4().hex[:6]}@example.com",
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


def _deactivate_company(empresa_id: uuid.UUID) -> None:
    db = db_module.SessionLocal()
    try:
        emp = db.query(models.Empresa).filter(models.Empresa.id == empresa_id).one()
        emp.is_active = False
        db.commit()
    finally:
        db.close()


def test_productos_and_ventas_routers_use_only_public_facades_and_no_reverse_delegation():
    """Verify AST boundaries for productos.py, ventas.py, and zero reverse delegation in internals."""
    router_expectations = [
        (REPO_ROOT / "app" / "routers" / "productos.py", "app.inventario.api", "InventarioFacade"),
        (REPO_ROOT / "app" / "routers" / "ventas.py", "app.pos_ventas.api", "VentasFacade"),
    ]
    forbidden_orm_calls = {"query", "add", "commit", "delete", "flush", "execute"}

    for router_path, expected_pkg, expected_facade in router_expectations:
        source = router_path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(router_path))
        imports_facade = False

        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                assert not node.module.startswith("app.services"), (
                    f"{router_path.name} must not import from {node.module}"
                )
                assert ".internal" not in node.module, (
                    f"{router_path.name} must not import internal module {node.module}"
                )
                if node.module in {expected_pkg, f"{expected_pkg}.facade"}:
                    if any(alias.name == expected_facade for alias in node.names):
                        imports_facade = True
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith("app.services"), (
                        f"{router_path.name} must not import {alias.name}"
                    )
                    assert ".internal" not in alias.name, (
                        f"{router_path.name} must not import internal module {alias.name}"
                    )
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                if isinstance(node.func.value, ast.Name) and node.func.value.id == "db":
                    assert node.func.attr not in forbidden_orm_calls, (
                        f"{router_path.name} must not call db.{node.func.attr}()"
                    )

        assert imports_facade, (
            f"{router_path.name} must import {expected_facade} from {expected_pkg}"
        )

    # Zero reverse delegation from module internals back into legacy app.services
    for internal_path in (
        REPO_ROOT / "app" / "pos_ventas" / "internal" / "service.py",
        REPO_ROOT / "app" / "inventario" / "internal" / "service.py",
    ):
        source = internal_path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(internal_path))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                assert not node.module.startswith("app.services"), (
                    f"{internal_path} must not delegate back to {node.module}"
                )
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith("app.services"), (
                        f"{internal_path} must not import legacy {alias.name}"
                    )


def test_facades_expose_immutable_dtos_for_inventory_and_pos_ventas(client):
    """InventarioFacade and VentasFacade must expose explicit methods returning frozen DTOs."""
    for method in (
        "crear_producto",
        "listar_productos_empresa",
        "obtener_producto",
        "actualizar_producto",
        "reabastecer_producto",
        "eliminar_producto",
        "guardar_imagen_producto",
        "validar_y_descontar_stock_atomic",
    ):
        assert hasattr(InventarioFacade, method), f"InventarioFacade missing {method}()"

    for method in (
        "registrar_venta_atomica",
        "listar_ventas_empresa",
        "obtener_actividad_ventas",
    ):
        assert hasattr(VentasFacade, method), f"VentasFacade missing {method}()"

    headers, empresa_id, _ = _register_admin(client, "dto")
    prod_resp = client.post(
        "/api/v1/productos",
        json={
            "nombre": "Arepa Maiz",
            "codigo_barras": f"770DTO{uuid.uuid4().hex[:6]}",
            "precio_costo": 1500.0,
            "precio_venta": 2500.0,
            "cantidad_actual": 10.0,
            "unidad_medida": "unidad",
        },
        headers=headers,
    )
    assert prod_resp.status_code == 201, prod_resp.text
    prod_id = uuid.UUID(prod_resp.json()["id"])

    sale_resp = client.post(
        f"/api/v1/ventas/{empresa_id}",
        json={"detalles": [{"producto_id": str(prod_id), "cantidad": 2.0}]},
        headers=headers,
    )
    assert sale_resp.status_code == 201, sale_resp.text

    db = db_module.SessionLocal()
    try:
        prod_dto = InventarioFacade.obtener_producto(
            producto_id=prod_id, empresa_id=empresa_id, db=db
        )
        assert is_dataclass(prod_dto) and not isinstance(prod_dto, models.Producto)
        with pytest.raises(FrozenInstanceError):
            prod_dto.nombre = "Mutado"

        inv_dto = InventarioFacade.listar_productos_empresa(empresa_id=empresa_id, db=db)
        assert is_dataclass(inv_dto)
        assert inv_dto.total_items == 1
        with pytest.raises(FrozenInstanceError):
            inv_dto.total_items = 99

        sales = VentasFacade.listar_ventas_empresa(
            empresa_id=empresa_id,
            current_empresa_id=empresa_id,
            db=db,
        )
        assert len(sales) == 1
        assert is_dataclass(sales[0]) and not isinstance(sales[0], models.Venta)
        assert len(sales[0].detalles) == 1
        assert is_dataclass(sales[0].detalles[0]) and not isinstance(
            sales[0].detalles[0], models.DetalleVenta
        )
        with pytest.raises(FrozenInstanceError):
            sales[0].total = 0.0
    finally:
        db.close()


def test_products_crud_restock_and_tenant_isolation(client):
    """Verify full product CRUD, restock via InventarioFacade, soft-delete, and tenant isolation."""
    headers_a, empresa_a, _ = _register_admin(client, "crud_a")
    headers_b, empresa_b, _ = _register_admin(client, "crud_b")

    # Create
    barcode = f"770CRUD{uuid.uuid4().hex[:6]}"
    create_resp = client.post(
        "/api/v1/productos",
        json={
            "nombre": "Azucar Manuelita 1kg",
            "codigo_barras": barcode,
            "precio_costo": 3000.0,
            "precio_venta": 4200.0,
            "cantidad_actual": 8.0,
            "unidad_medida": "kilo",
        },
        headers=headers_a,
    )
    assert create_resp.status_code == 201, create_resp.text
    prod_id = create_resp.json()["id"]
    assert create_resp.json()["precio_costo"] == 3000.0

    # List & Get own product
    list_resp = client.get("/api/v1/productos", headers=headers_a)
    assert list_resp.status_code == 200
    assert list_resp.json()["total_items"] == 1

    get_resp = client.get(f"/api/v1/productos/{prod_id}", headers=headers_a)
    assert get_resp.status_code == 200
    assert get_resp.json()["nombre"] == "Azucar Manuelita 1kg"

    # Cross-tenant isolation: Tenant B cannot read, update, or delete Tenant A's product
    assert client.get(f"/api/v1/productos/{prod_id}", headers=headers_b).status_code == 404
    assert (
        client.put(f"/api/v1/productos/{prod_id}", json={"nombre": "Hack"}, headers=headers_b).status_code
        == 404
    )
    assert client.delete(f"/api/v1/productos/{prod_id}", headers=headers_b).status_code == 404

    # Update
    upd_resp = client.put(
        f"/api/v1/productos/{prod_id}",
        json={"nombre": "Azucar Morena 1kg", "precio_venta": 4500.0},
        headers=headers_a,
    )
    assert upd_resp.status_code == 200, upd_resp.text
    assert upd_resp.json()["nombre"] == "Azucar Morena 1kg"
    assert upd_resp.json()["precio_venta"] == 4500.0

    # Restock via InventarioFacade
    db = db_module.SessionLocal()
    try:
        restocked = InventarioFacade.reabastecer_producto(
            producto_id=uuid.UUID(prod_id),
            empresa_id=empresa_a,
            cantidad=Decimal("7.5"),
            db=db,
            nuevo_precio_costo=Decimal("3200.00"),
            nuevo_precio_venta=Decimal("4700.00"),
        )
        assert restocked.cantidad_actual == 15.5
        assert restocked.precio_costo == 3200.0
        assert restocked.precio_venta == 4700.0

        # Restock against inactive company fails with uniform 404
        _deactivate_company(empresa_b)
        with pytest.raises(HTTPException) as exc_inact:
            InventarioFacade.reabastecer_producto(
                producto_id=uuid.UUID(prod_id),
                empresa_id=empresa_b,
                cantidad=Decimal("1.0"),
                db=db,
            )
        assert exc_inact.value.status_code == 404
        assert exc_inact.value.detail == "Empresa no encontrada"
    finally:
        db.close()

    # Soft delete
    del_resp = client.delete(f"/api/v1/productos/{prod_id}", headers=headers_a)
    assert del_resp.status_code == 200
    assert del_resp.json()["mensaje"] == "Producto eliminado exitosamente"
    assert client.get(f"/api/v1/productos/{prod_id}", headers=headers_a).status_code == 404


def test_pos_checkout_stock_deduction_deterministic_order_and_422_insufficient_stock(
    client, monkeypatch
):
    """Verify checkout stock deduction, 422 on insufficient stock, and deterministic lock order."""
    headers_a, empresa_a, _ = _register_admin(client, "pos_a")
    headers_b, empresa_b, _ = _register_admin(client, "pos_b")

    prod_resp = client.post(
        "/api/v1/productos",
        json={
            "nombre": "Aceite Girasol 1L",
            "codigo_barras": f"770POS{uuid.uuid4().hex[:6]}",
            "precio_costo": 7000.0,
            "precio_venta": 9500.0,
            "cantidad_actual": 3.0,
            "unidad_medida": "litro",
        },
        headers=headers_a,
    )
    assert prod_resp.status_code == 201
    prod_id = prod_resp.json()["id"]

    # Insufficient stock -> HTTP 422 and stock preserved
    over = client.post(
        f"/api/v1/ventas/{empresa_a}",
        json={"detalles": [{"producto_id": prod_id, "cantidad": 5.0}]},
        headers=headers_a,
    )
    assert over.status_code == 422
    assert "Stock insuficiente" in over.json()["detail"]
    assert client.get(f"/api/v1/productos/{prod_id}", headers=headers_a).json()["cantidad_actual"] == 3.0

    # Cross-tenant sale attempt -> 403
    foreign_sale = client.post(
        f"/api/v1/ventas/{empresa_a}",
        json={"detalles": [{"producto_id": prod_id, "cantidad": 1.0}]},
        headers=headers_b,
    )
    assert foreign_sale.status_code == 403

    # Valid checkout -> 201 and stock deducted to 1.0
    ok_sale = client.post(
        f"/api/v1/ventas/{empresa_a}",
        json={"detalles": [{"producto_id": prod_id, "cantidad": 2.0}]},
        headers=headers_a,
    )
    assert ok_sale.status_code == 201, ok_sale.text
    assert ok_sale.json()["total"] == 19000.0
    assert client.get(f"/api/v1/productos/{prod_id}", headers=headers_a).json()["cantidad_actual"] == 1.0

    # Deterministic ascending str(producto_id) ordering in VentasFacade.registrar_venta_atomica
    high_id = uuid.UUID("ffffffff-ffff-4fff-8fff-ffffffffffff")
    low_id = uuid.UUID("00000000-0000-4000-8000-000000000001")
    called_order: list[uuid.UUID] = []

    class _FakeDB:
        def add(self, obj):
            if getattr(obj, "id", None) is None and hasattr(obj, "total"):
                obj.id = uuid.uuid4()

        def flush(self):
            pass

        def commit(self):
            pass

        def rollback(self):
            pass

    monkeypatch.setattr(
        AuthTenancyFacade,
        "ensure_active_company",
        staticmethod(lambda empresa_id, db: None),
    )

    def _fake_deduct(empresa_id, producto_id, cantidad, db):
        called_order.append(producto_id)
        return StockDeductionResultDTO(
            producto_id=producto_id,
            nombre=f"P-{producto_id}",
            precio_unitario=Decimal("500.00"),
            cantidad_descontada=cantidad,
            subtotal=Decimal("500.00") * cantidad,
            stock_restante=Decimal("10.00"),
            codigo_barras=f"CB-{str(producto_id)[:6]}",
            unidad_medida="unidad",
        )

    monkeypatch.setattr(
        InventarioFacade,
        "validar_y_descontar_stock_atomic",
        staticmethod(_fake_deduct),
    )

    fake_user = SimpleNamespace(
        id=uuid.uuid4(),
        empresa_id=empresa_b,
        nombre="Admin B",
        email="b@example.com",
    )
    summary = VentasFacade.registrar_venta_atomica(
        empresa_id=empresa_b,
        data=VentaCrear(
            detalles=[
                DetalleVentaCrear(producto_id=high_id, cantidad=Decimal("1")),
                DetalleVentaCrear(producto_id=low_id, cantidad=Decimal("2")),
            ]
        ),
        current_user=fake_user,
        db=_FakeDB(),
    )
    assert called_order == [low_id, high_id]
    assert summary.total == 1500.0


def test_sales_history_and_activity_preserve_snapshots_after_rename_and_deactivation(client):
    """Sales history & activity endpoints serialize preserved snapshots and enforce isolation."""
    headers_a, empresa_a, user_a = _register_admin(client, "hist_a")
    headers_b, empresa_b, _ = _register_admin(client, "hist_b")

    barcode = f"770HIST{uuid.uuid4().hex[:6]}"
    prod = client.post(
        "/api/v1/productos",
        json={
            "nombre": "Chocolate Huila 500g",
            "codigo_barras": barcode,
            "precio_costo": 4000.0,
            "precio_venta": 6200.0,
            "cantidad_actual": 10.0,
            "unidad_medida": "gramo",
        },
        headers=headers_a,
    )
    assert prod.status_code == 201
    prod_id = prod.json()["id"]

    sale = client.post(
        f"/api/v1/ventas/{empresa_a}",
        json={"detalles": [{"producto_id": prod_id, "cantidad": 2.0}]},
        headers=headers_a,
    )
    assert sale.status_code == 201

    # Rename, reprice, and deactivate product
    assert (
        client.put(
            f"/api/v1/productos/{prod_id}",
            json={"nombre": "Chocolate Nuevo", "precio_venta": 8000.0},
            headers=headers_a,
        ).status_code
        == 200
    )
    assert client.delete(f"/api/v1/productos/{prod_id}", headers=headers_a).status_code == 200

    # History preserves snapshots
    hist = client.get(f"/api/v1/ventas/{empresa_a}", headers=headers_a)
    assert hist.status_code == 200, hist.text
    det = hist.json()[0]["detalles"][0]
    assert det["producto_nombre"] == "Chocolate Huila 500g"
    assert det["producto_nombre_snapshot"] == "Chocolate Huila 500g"
    assert det["producto_codigo_snapshot"] == barcode
    assert det["producto_unidad_snapshot"] == "gramo"
    assert det["precio_unitario"] == 6200.0

    # Activity (filtered by seller + invalid date -> 400)
    act = client.get(f"/api/v1/ventas/actividad?usuario_id={user_a}", headers=headers_a)
    assert act.status_code == 200, act.text
    assert act.json()[0]["detalles"][0]["producto_nombre"] == "Chocolate Huila 500g"

    bad_date = client.get("/api/v1/ventas/actividad?fecha=2026-99-99", headers=headers_a)
    assert bad_date.status_code == 400

    # Cross-tenant history read blocked with 403
    assert client.get(f"/api/v1/ventas/{empresa_a}", headers=headers_b).status_code == 403
    assert empresa_b != empresa_a
