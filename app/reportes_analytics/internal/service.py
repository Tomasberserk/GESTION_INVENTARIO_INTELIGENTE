"""Internal read projections, financial calculations, and Excel exports for reportes_analytics."""
import io
from datetime import date, datetime, time, timedelta, timezone, tzinfo
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import HTTPException, status
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from sqlalchemy import func
from sqlalchemy.orm import Session

from app import models
from app.pos_ventas.api.facade import VentasFacade
from app.reportes_analytics.api.contracts import (
    AlertaVencimientoItemDTO,
    DailyMetricsDTO,
    DashboardSummaryDTO,
    ExcelExportDTO,
    FinancialSummaryDTO,
    PeriodoReporte,
    StockBajoItemDTO,
    TopProductoItemDTO,
)

EXCEL_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
_VALID_PERIODOS = {"dia", "semana", "mes", "anio"}
_HEADER_FILL = PatternFill("solid", fgColor="A78BFA")  # neiva-purple
_HEADER_FONT = Font(bold=True, color="FFFFFF")
_EXCEL_COLUMNS = [
    "ID Venta",
    "Fecha",
    "Producto",
    "Cantidad",
    "Precio Unitario",
    "Subtotal",
    "Total Venta",
]


def _get_bogota_tz() -> tzinfo:
    """Return America/Bogota tzinfo with fixed UTC-5 fallback when tzdata is absent."""
    try:
        return ZoneInfo("America/Bogota")
    except ZoneInfoNotFoundError:
        return timezone(timedelta(hours=-5))


def _ensure_tenant_access(empresa_id: UUID, current_empresa_id: UUID) -> None:
    """Reject cross-tenant analytics access with HTTP 403."""
    if current_empresa_id != empresa_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Acceso no autorizado",
        )


def _normalize_aware(dt: datetime) -> datetime:
    """Ensure datetime is timezone-aware (assuming UTC when naive)."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def _parse_reference_date(fecha: date | str | None, bogota_tz: tzinfo) -> date:
    """Parse optional YYYY-MM-DD reference date or default to today in America/Bogota."""
    if fecha is None:
        return datetime.now(bogota_tz).date()
    if isinstance(fecha, date) and not isinstance(fecha, datetime):
        return fecha
    if isinstance(fecha, str):
        try:
            return date.fromisoformat(fecha)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Formato de fecha inválido. Use YYYY-MM-DD",
            ) from exc
    raise HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        detail="Formato de fecha inválido. Use YYYY-MM-DD",
    )


def _resolve_period_bounds(
    periodo: PeriodoReporte,
    fecha: date | str | None,
) -> tuple[datetime, datetime]:
    """Compute exact half-open [inicio, fin) bounds in America/Bogota."""
    if periodo not in _VALID_PERIODOS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Periodo inválido. Valores permitidos: dia, semana, mes, anio",
        )

    bogota_tz = _get_bogota_tz()
    ref_date = _parse_reference_date(fecha, bogota_tz)

    if periodo == "dia":
        inicio = datetime.combine(ref_date, time.min, tzinfo=bogota_tz)
        fin = inicio + timedelta(days=1)
        return inicio.astimezone(timezone.utc), fin.astimezone(timezone.utc)

    if periodo == "semana":
        lunes = ref_date - timedelta(days=ref_date.weekday())
        inicio = datetime.combine(lunes, time.min, tzinfo=bogota_tz)
        fin = datetime.combine(lunes + timedelta(days=7), time.min, tzinfo=bogota_tz)
        return inicio.astimezone(timezone.utc), fin.astimezone(timezone.utc)

    if periodo == "mes":
        primer_dia = ref_date.replace(day=1)
        if ref_date.month == 12:
            siguiente_mes = date(ref_date.year + 1, 1, 1)
        else:
            siguiente_mes = date(ref_date.year, ref_date.month + 1, 1)
        inicio = datetime.combine(primer_dia, time.min, tzinfo=bogota_tz)
        fin = datetime.combine(siguiente_mes, time.min, tzinfo=bogota_tz)
        return inicio.astimezone(timezone.utc), fin.astimezone(timezone.utc)

    # periodo == "anio"
    inicio = datetime.combine(date(ref_date.year, 1, 1), time.min, tzinfo=bogota_tz)
    fin = datetime.combine(date(ref_date.year + 1, 1, 1), time.min, tzinfo=bogota_tz)
    return inicio.astimezone(timezone.utc), fin.astimezone(timezone.utc)


def get_daily_summary(empresa_id: UUID, ventas_hoy: int, ingresos_hoy: float) -> DailyMetricsDTO:
    """Build an immutable daily summary projection DTO."""
    return DailyMetricsDTO(
        empresa_id=empresa_id,
        ventas_hoy=ventas_hoy,
        ingresos_hoy=ingresos_hoy,
    )


def build_dashboard(
    empresa_id: UUID,
    current_empresa_id: UUID,
    db: Session,
) -> DashboardSummaryDTO:
    """Build the full immutable dashboard projection for the authorized tenant."""
    _ensure_tenant_access(empresa_id=empresa_id, current_empresa_id=current_empresa_id)

    bogota_tz = _get_bogota_tz()
    ahora_col = datetime.now(bogota_tz)
    hoy = ahora_col.date()
    hoy_inicio = datetime.combine(hoy, time.min, tzinfo=bogota_tz).astimezone(timezone.utc)

    ventas_hoy = (
        db.query(func.count(models.Venta.id))
        .filter(
            models.Venta.empresa_id == empresa_id,
            models.Venta.fecha_venta >= hoy_inicio,
        )
        .scalar()
        or 0
    )

    ingresos_hoy = (
        db.query(func.sum(models.Venta.total))
        .filter(
            models.Venta.empresa_id == empresa_id,
            models.Venta.fecha_venta >= hoy_inicio,
        )
        .scalar()
        or 0
    )

    total_productos = (
        db.query(func.count(models.Producto.id))
        .filter(
            models.Producto.empresa_id == empresa_id,
            models.Producto.is_active.is_(True),
        )
        .scalar()
        or 0
    )

    stock_bajo = (
        db.query(models.Producto)
        .filter(
            models.Producto.empresa_id == empresa_id,
            models.Producto.is_active.is_(True),
            models.Producto.cantidad_actual <= 5,
        )
        .all()
    )

    top_rows = (
        db.query(
            models.Producto.nombre,
            func.sum(models.DetalleVenta.cantidad).label("total_vendido"),
        )
        .join(models.DetalleVenta, models.DetalleVenta.producto_id == models.Producto.id)
        .filter(
            models.Producto.empresa_id == empresa_id,
            models.Producto.is_active.is_(True),
        )
        .group_by(models.Producto.id, models.Producto.nombre)
        .order_by(func.sum(models.DetalleVenta.cantidad).desc())
        .limit(5)
        .all()
    )

    limite_vencimiento = hoy + timedelta(days=15)
    proximos_a_vencer = (
        db.query(models.Producto)
        .filter(
            models.Producto.empresa_id == empresa_id,
            models.Producto.is_active.is_(True),
            models.Producto.fecha_vencimiento.isnot(None),
            models.Producto.fecha_vencimiento <= limite_vencimiento,
        )
        .order_by(models.Producto.fecha_vencimiento)
        .all()
    )

    empresa = db.query(models.Empresa).filter(models.Empresa.id == empresa_id).first()

    dias_trial_restantes = None
    if empresa and empresa.trial_expires_at:
        trial_dt = _normalize_aware(empresa.trial_expires_at)
        delta = trial_dt - datetime.now(timezone.utc)
        dias_trial_restantes = max(0, delta.days)

    return DashboardSummaryDTO(
        ventas_hoy=int(ventas_hoy),
        ingresos_hoy=float(ingresos_hoy),
        total_productos=int(total_productos),
        stock_bajo=tuple(
            StockBajoItemDTO(
                id=str(p.id),
                nombre=p.nombre,
                cantidad=float(p.cantidad_actual),
            )
            for p in stock_bajo
        ),
        top_productos=tuple(
            TopProductoItemDTO(
                nombre=row.nombre,
                total_vendido=float(row.total_vendido),
            )
            for row in top_rows
        ),
        alertas_vencimiento=tuple(
            AlertaVencimientoItemDTO(
                id=str(p.id),
                nombre=p.nombre,
                fecha_vencimiento=p.fecha_vencimiento,
                dias_restantes=(p.fecha_vencimiento - hoy).days,
            )
            for p in proximos_a_vencer
        ),
        dias_trial_restantes=dias_trial_restantes,
        plan=empresa.plan.value if empresa and empresa.plan else "basic",
    )


def get_financial_summary(
    empresa_id: UUID,
    current_empresa_id: UUID,
    db: Session,
) -> FinancialSummaryDTO:
    """Compute the 6-field financial summary preserving live Producto.precio_costo COGS."""
    _ensure_tenant_access(empresa_id=empresa_id, current_empresa_id=current_empresa_id)

    inversion_activa = (
        db.query(func.sum(models.Producto.cantidad_actual * models.Producto.precio_costo))
        .filter(
            models.Producto.empresa_id == empresa_id,
            models.Producto.is_active.is_(True),
        )
        .scalar()
        or 0
    )

    ingresos_totales = (
        db.query(func.sum(models.Venta.total))
        .filter(models.Venta.empresa_id == empresa_id)
        .scalar()
        or 0
    )

    cogs_total = (
        db.query(func.sum(models.DetalleVenta.cantidad * models.Producto.precio_costo))
        .join(
            models.Producto,
            models.DetalleVenta.producto_id == models.Producto.id,
        )
        .filter(models.Producto.empresa_id == empresa_id)
        .scalar()
        or 0
    )

    ganancia_neta = float(ingresos_totales) - float(cogs_total)

    productos_bajo_stock = (
        db.query(models.Producto)
        .filter(
            models.Producto.empresa_id == empresa_id,
            models.Producto.is_active.is_(True),
            models.Producto.cantidad_actual <= 5,
        )
        .all()
    )

    costo_reposicion_bajo_stock = sum(
        max(0.0, 15.0 - float(p.cantidad_actual)) * float(p.precio_costo)
        for p in productos_bajo_stock
    )

    return FinancialSummaryDTO(
        inversion_activa=float(inversion_activa),
        ingresos_totales=float(ingresos_totales),
        cogs_total=float(cogs_total),
        ganancia_neta=float(ganancia_neta),
        costo_reposicion_bajo_stock=float(costo_reposicion_bajo_stock),
        costo_reposicion_total_sugerido=float(cogs_total) + float(costo_reposicion_bajo_stock),
    )


def export_sales_excel(
    empresa_id: UUID,
    current_empresa_id: UUID,
    db: Session,
    periodo: PeriodoReporte | None = None,
    fecha: date | str | None = None,
) -> ExcelExportDTO:
    """Generate an in-memory .xlsx sales report using VentasFacade snapshots."""
    _ensure_tenant_access(empresa_id=empresa_id, current_empresa_id=current_empresa_id)

    if periodo is None:
        if fecha is not None:
            _parse_reference_date(fecha, _get_bogota_tz())
        ventas = VentasFacade.listar_ventas_empresa(
            empresa_id=empresa_id,
            current_empresa_id=current_empresa_id,
            db=db,
        )
    else:
        inicio, fin = _resolve_period_bounds(periodo=periodo, fecha=fecha)
        raw_ventas = VentasFacade.listar_ventas_empresa(
            empresa_id=empresa_id,
            current_empresa_id=current_empresa_id,
            db=db,
            fecha_inicio=inicio,
            fecha_fin=fin,
        )
        ventas = [
            venta
            for venta in raw_ventas
            if inicio <= _normalize_aware(venta.fecha_venta) < fin
        ]

    wb = Workbook()
    ws = wb.active
    ws.title = "Ventas"

    ws.append(_EXCEL_COLUMNS)
    for celda in ws[1]:
        celda.font = _HEADER_FONT
        celda.fill = _HEADER_FILL
        celda.alignment = Alignment(horizontal="center")

    for venta in ventas:
        for detalle in venta.detalles:
            ws.append([
                str(venta.id),
                venta.fecha_venta.strftime("%Y-%m-%d %H:%M"),
                detalle.producto_nombre_snapshot or "",
                detalle.cantidad,
                float(detalle.precio_unitario),
                float(detalle.subtotal),
                float(venta.total),
            ])

    for col in ws.columns:
        max_len = max((len(str(c.value)) for c in col if c.value), default=10)
        ws.column_dimensions[col[0].column_letter].width = min(max_len + 4, 40)

    output = io.BytesIO()
    wb.save(output)
    return ExcelExportDTO(
        content=output.getvalue(),
        filename=f"ventas_{empresa_id}.xlsx",
        media_type=EXCEL_MEDIA_TYPE,
    )
