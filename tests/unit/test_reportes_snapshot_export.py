"""Regression tests for historical sale exports through ReportesFacade."""
from datetime import datetime, timezone
from io import BytesIO
from uuid import uuid4

from openpyxl import load_workbook

from app.pos_ventas.api.contracts import SaleDetailDTO, SaleRecordDTO
from app.pos_ventas.api.facade import VentasFacade
from app.reportes_analytics.api import ReportesFacade


def test_sales_excel_export_uses_name_snapshot_via_reportes_facade(monkeypatch):
    """Export via ReportesFacade must consume VentasFacade snapshots without DetalleVenta.producto."""
    empresa_id = uuid4()
    detail = SaleDetailDTO(
        id=uuid4(),
        producto_id=uuid4(),
        cantidad=1.0,
        precio_unitario=6500.0,
        subtotal=6500.0,
        producto_nombre_snapshot="Café Histórico 250g",
        producto_codigo_snapshot="7700001112223",
        producto_unidad_snapshot="unidad",
    )
    sale = SaleRecordDTO(
        id=uuid4(),
        empresa_id=empresa_id,
        fecha_venta=datetime(2026, 11, 27, 12, 0, tzinfo=timezone.utc),
        total=6500.0,
        usuario_id=uuid4(),
        vendedor_nombre_snapshot="Admin Tienda",
        detalles=(detail,),
    )
    monkeypatch.setattr(VentasFacade, "listar_ventas_empresa", staticmethod(lambda **_kwargs: [sale]))

    export = ReportesFacade.exportar_ventas_excel(
        empresa_id=empresa_id,
        current_empresa_id=empresa_id,
        db=object(),
    )

    assert export.filename == f"ventas_{empresa_id}.xlsx"
    assert export.media_type == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    workbook = load_workbook(BytesIO(export.content), data_only=True)
    assert workbook.active["C2"].value == "Café Histórico 250g"
