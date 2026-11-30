"""Executable closure contract for DAT-03 / ADR-006.

This suite keeps the final tenancy-isolation rules aligned across runtime metadata,
public facade boundaries, and the documentation used for MVP evaluation.
"""
import ast
from pathlib import Path

from app import models
from app.database import Base

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_dat03_runtime_keeps_only_three_internal_foreign_keys_and_indexed_tenant_uuids():
    """No cross-module FK or ORM relationship may return after revisions 014 and 015."""
    actual_fks = {
        (table_name, fk.parent.name, fk.target_fullname)
        for table_name, table in Base.metadata.tables.items()
        for fk in table.foreign_keys
    }
    assert actual_fks == {
        ("usuarios", "empresa_id", "empresas.id"),
        ("detalles_venta", "venta_id", "ventas.id"),
        ("soporte_mensajes", "ticket_id", "soporte_tickets.id"),
    }

    for table_name, index_name in {
        "productos": "idx_productos_empresa",
        "ventas": "idx_ventas_empresa_fecha",
        "soporte_tickets": "idx_soporte_tickets_empresa",
        "agent_commands": "idx_agent_commands_empresa",
    }.items():
        table = Base.metadata.tables[table_name]
        assert table.c.empresa_id.nullable is False
        assert not table.c.empresa_id.foreign_keys
        assert index_name in {index.name for index in table.indexes}

    assert set(models.DetalleVenta.__mapper__.relationships.keys()) == {"venta"}
    assert {"producto_nombre_snapshot", "producto_codigo_snapshot", "producto_unidad_snapshot"}.issubset(
        models.DetalleVenta.__table__.columns.keys()
    )


def test_dat03_cross_module_callers_use_only_public_auth_tenancy_facade():
    """Business callers may consume the facade but never auth_tenancy internals."""
    callers = [
        REPO_ROOT / "app" / "dependencies.py",
        REPO_ROOT / "app" / "services" / "producto_service.py",
        REPO_ROOT / "app" / "services" / "venta_service.py",
        REPO_ROOT / "app" / "soporte_crm" / "internal" / "service.py",
        REPO_ROOT / "app" / "services" / "agente" / "agent_orchestrator.py",
    ]

    for path in callers:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        imports_facade = False
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                assert not node.module.startswith("app.auth_tenancy.internal")
                if node.module == "app.auth_tenancy.api.facade":
                    imports_facade = any(
                        alias.name == "AuthTenancyFacade" for alias in node.names
                    ) or imports_facade
            elif isinstance(node, ast.Import):
                assert all(
                    not alias.name.startswith("app.auth_tenancy.internal")
                    for alias in node.names
                )
        assert imports_facade, f"{path.name} must use AuthTenancyFacade"


def test_dat03_documentation_matches_migrations_014_and_015():
    """Architecture and data guides must state the accepted DAT-03 end state."""
    module_boundaries = (REPO_ROOT / "02-domain" / "module-boundaries.md").read_text(
        encoding="utf-8"
    )
    data_readme = (REPO_ROOT / "06-data" / "README.md").read_text(encoding="utf-8")
    conventions = (REPO_ROOT / "06-data" / "database-conventions.md").read_text(
        encoding="utf-8"
    )
    migrations = (REPO_ROOT / "06-data" / "migrations.md").read_text(encoding="utf-8")
    data_models = (REPO_ROOT / "06-data" / "models.md").read_text(encoding="utf-8")

    assert "3 internal foreign keys" in module_boundaries
    assert "AuthTenancyFacade.ensure_active_company()" in module_boundaries
    assert "[x] Zero foreign keys cross module boundaries" in data_readme
    assert "Migrations 001 through 015" in data_readme
    assert "| 014 |" in migrations and "| 015 |" in migrations
    assert "producto_nombre_snapshot" in data_models
    assert "producto_codigo_snapshot" in data_models
    assert "producto_unidad_snapshot" in data_models
    assert "uq_producto_empresa_barras_activo" in conventions
