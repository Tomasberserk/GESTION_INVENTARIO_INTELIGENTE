"""Immutable DTO contracts exposed by inventario."""
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID


@dataclass(frozen=True)
class StockDeductionResultDTO:
    """Snapshot returned after locking and deducting product inventory."""

    producto_id: UUID
    nombre: str
    precio_unitario: Decimal
    cantidad_descontada: Decimal
    subtotal: Decimal
    stock_restante: Decimal
    codigo_barras: str
    unidad_medida: str


@dataclass(frozen=True)
class ProductDTO:
    """Immutable catalog product contract exposed by InventarioFacade."""

    id: UUID
    empresa_id: UUID
    nombre: str
    codigo_barras: str
    precio_costo: float
    precio_venta: float
    cantidad_actual: float
    unidad_medida: str
    fecha_vencimiento: date | None
    categoria: str | None
    foto_url: str | None
    created_at: datetime
    is_active: bool


@dataclass(frozen=True)
class InventoryListDTO:
    """Immutable tenant inventory listing contract."""

    tienda: str
    total_items: int
    inventario: tuple[ProductDTO, ...]
