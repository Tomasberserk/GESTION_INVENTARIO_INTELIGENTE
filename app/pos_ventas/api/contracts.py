"""Immutable DTO contracts exposed by pos_ventas."""
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID


@dataclass(frozen=True)
class SaleSummaryDTO:
    """Immutable summary of a completed POS sale transaction."""

    venta_id: UUID
    empresa_id: UUID
    total: float
    mensaje: str


@dataclass(frozen=True)
class SaleDetailDTO:
    """Immutable sale line item carrying preserved historical product snapshots."""

    id: UUID
    producto_id: UUID
    cantidad: float
    precio_unitario: float
    subtotal: float
    producto_nombre_snapshot: str | None
    producto_codigo_snapshot: str | None
    producto_unidad_snapshot: str | None


@dataclass(frozen=True)
class SaleRecordDTO:
    """Immutable historical sale record returned by VentasFacade."""

    id: UUID
    empresa_id: UUID
    fecha_venta: datetime
    total: float
    usuario_id: UUID | None
    vendedor_nombre_snapshot: str | None
    detalles: tuple[SaleDetailDTO, ...]
