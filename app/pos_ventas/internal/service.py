"""Internal POS checkout and sales history operations (zero legacy service delegation)."""
import time as time_module
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import HTTPException, status
from sqlalchemy.orm import Session, joinedload

from app import models
from app.auth_tenancy.api.facade import AuthTenancyFacade
from app.inventario.api.facade import InventarioFacade
from app.platform.metrics import record_checkout_phase_duration, record_sale_completed
from app.pos_ventas.api.contracts import (
    SaleDetailDTO,
    SaleRecordDTO,
    SaleSummaryDTO,
)
from app.schemas.venta import VentaCrear

try:
    COLOMBIA_TZ = ZoneInfo("America/Bogota")
except Exception:
    COLOMBIA_TZ = timezone(timedelta(hours=-5))


def _to_sale_record_dto(venta: models.Venta) -> SaleRecordDTO:
    detalles_dto = tuple(
        SaleDetailDTO(
            id=d.id,
            producto_id=d.producto_id,
            cantidad=float(d.cantidad),
            precio_unitario=float(d.precio_unitario),
            subtotal=float(d.subtotal),
            producto_nombre_snapshot=d.producto_nombre_snapshot,
            producto_codigo_snapshot=d.producto_codigo_snapshot,
            producto_unidad_snapshot=d.producto_unidad_snapshot,
        )
        for d in venta.detalles
    )
    return SaleRecordDTO(
        id=venta.id,
        empresa_id=venta.empresa_id,
        fecha_venta=venta.fecha_venta,
        total=float(venta.total),
        usuario_id=venta.usuario_id,
        vendedor_nombre_snapshot=venta.vendedor_nombre_snapshot,
        detalles=detalles_dto,
    )


def execute_checkout(
    empresa_id: UUID,
    data: VentaCrear,
    current_user: Any,
    db: Session,
    commit: bool = True,
) -> SaleSummaryDTO:
    """Register a POS sale transaction atomically using public module facades."""
    if current_user.empresa_id != empresa_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No tienes permiso para operar en esta empresa",
        )

    tenancy_started = time_module.perf_counter()
    AuthTenancyFacade.ensure_active_company(empresa_id=empresa_id, db=db)
    record_checkout_phase_duration(
        "tenancy", time_module.perf_counter() - tenancy_started
    )

    sale_initialize_started = time_module.perf_counter()
    nueva_venta = models.Venta(
        empresa_id=empresa_id,
        total=Decimal("0.00"),
        fecha_venta=datetime.now(COLOMBIA_TZ),
        is_active=True,
        usuario_id=current_user.id,
        vendedor_nombre_snapshot=current_user.nombre or current_user.email,
    )
    db.add(nueva_venta)
    db.flush()
    record_checkout_phase_duration(
        "sale_initialize", time_module.perf_counter() - sale_initialize_started
    )

    total_venta = Decimal("0.00")

    try:
        stock_lock_started = time_module.perf_counter()
        # Orden determinista por producto_id antes de adquirir locks SELECT FOR UPDATE (ADR-003)
        detalles_ordenados = sorted(data.detalles, key=lambda item: str(item.producto_id))
        for item in detalles_ordenados:
            stock_dto = InventarioFacade.validar_y_descontar_stock_atomic(
                empresa_id=empresa_id,
                producto_id=item.producto_id,
                cantidad=item.cantidad,
                db=db,
            )
            total_venta += stock_dto.subtotal

            detalle = models.DetalleVenta(
                venta_id=nueva_venta.id,
                producto_id=item.producto_id,
                cantidad=item.cantidad,
                precio_unitario=stock_dto.precio_unitario,
                subtotal=stock_dto.subtotal,
                producto_nombre_snapshot=stock_dto.nombre,
                producto_codigo_snapshot=stock_dto.codigo_barras,
                producto_unidad_snapshot=stock_dto.unidad_medida,
            )
            db.add(detalle)

        record_checkout_phase_duration(
            "stock_lock", time_module.perf_counter() - stock_lock_started
        )

        nueva_venta.total = total_venta

        if commit:
            commit_started = time_module.perf_counter()
            db.commit()
            record_checkout_phase_duration(
                "commit", time_module.perf_counter() - commit_started
            )
            record_sale_completed()
        else:
            db.flush()

    except HTTPException:
        db.rollback()
        raise
    except Exception as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Error interno al procesar la venta",
        ) from exc

    return SaleSummaryDTO(
        venta_id=nueva_venta.id,
        empresa_id=empresa_id,
        total=float(total_venta),
        mensaje="Venta registrada exitosamente",
    )


def list_company_sales(
    empresa_id: UUID,
    current_empresa_id: UUID,
    db: Session,
    fecha_inicio: datetime | None = None,
    fecha_fin: datetime | None = None,
) -> list[SaleRecordDTO]:
    """Return historical sales for an active company after enforcing tenant ownership."""
    if current_empresa_id != empresa_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Acceso no autorizado",
        )

    AuthTenancyFacade.ensure_active_company(empresa_id=empresa_id, db=db)

    ahora = datetime.now(timezone.utc)
    inicio = fecha_inicio or (ahora - timedelta(days=30))
    fin = fecha_fin or ahora

    ventas = (
        db.query(models.Venta)
        .filter(
            models.Venta.empresa_id == empresa_id,
            models.Venta.is_active.is_(True),
            models.Venta.fecha_venta >= inicio,
            models.Venta.fecha_venta <= fin,
        )
        .options(joinedload(models.Venta.detalles))
        .order_by(models.Venta.fecha_venta.desc())
        .all()
    )
    return [_to_sale_record_dto(v) for v in ventas]


def list_sales_activity(
    empresa_id: UUID,
    db: Session,
    fecha: str | None = None,
    usuario_id: UUID | None = None,
) -> list[SaleRecordDTO]:
    """Return chronological LIFO sales activity for a commercial day in Colombia."""
    AuthTenancyFacade.ensure_active_company(empresa_id=empresa_id, db=db)

    if not fecha:
        fecha_dt = datetime.now(COLOMBIA_TZ).date()
    else:
        try:
            fecha_dt = date.fromisoformat(fecha)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Formato de fecha inválido. Use YYYY-MM-DD",
            ) from exc

    inicio = datetime.combine(fecha_dt, time.min, tzinfo=COLOMBIA_TZ)
    fin = inicio + timedelta(days=1)

    if usuario_id:
        AuthTenancyFacade.ensure_company_seller(
            usuario_id=usuario_id,
            empresa_id=empresa_id,
            db=db,
        )

    query = (
        db.query(models.Venta)
        .options(joinedload(models.Venta.detalles))
        .filter(
            models.Venta.empresa_id == empresa_id,
            models.Venta.is_active.is_(True),
            models.Venta.fecha_venta >= inicio,
            models.Venta.fecha_venta < fin,
        )
    )

    if usuario_id:
        query = query.filter(models.Venta.usuario_id == usuario_id)

    ventas = query.order_by(models.Venta.fecha_venta.desc(), models.Venta.id.desc()).all()
    return [_to_sale_record_dto(v) for v in ventas]
