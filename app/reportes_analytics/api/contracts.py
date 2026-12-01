"""Immutable DTO contracts exposed by reportes_analytics."""
from dataclasses import dataclass
from datetime import date
from typing import Literal
from uuid import UUID

PeriodoReporte = Literal["dia", "semana", "mes", "anio"]


@dataclass(frozen=True)
class DailyMetricsDTO:
    """Consolidated daily financial metrics for a tenant store."""

    empresa_id: UUID
    ventas_hoy: int
    ingresos_hoy: float


@dataclass(frozen=True)
class StockBajoItemDTO:
    """Immutable low-stock inventory alert item."""

    id: str
    nombre: str
    cantidad: float


@dataclass(frozen=True)
class TopProductoItemDTO:
    """Immutable top-selling product entry."""

    nombre: str
    total_vendido: float


@dataclass(frozen=True)
class AlertaVencimientoItemDTO:
    """Immutable expiring-product alert entry."""

    id: str
    nombre: str
    fecha_vencimiento: date
    dias_restantes: int


@dataclass(frozen=True)
class DashboardSummaryDTO:
    """Immutable dashboard projection for a tenant company."""

    ventas_hoy: int
    ingresos_hoy: float
    total_productos: int
    stock_bajo: tuple[StockBajoItemDTO, ...]
    top_productos: tuple[TopProductoItemDTO, ...]
    alertas_vencimiento: tuple[AlertaVencimientoItemDTO, ...]
    dias_trial_restantes: int | None
    plan: str


@dataclass(frozen=True)
class FinancialSummaryDTO:
    """Immutable financial analytics summary for a tenant company."""

    inversion_activa: float
    ingresos_totales: float
    cogs_total: float
    ganancia_neta: float
    costo_reposicion_bajo_stock: float
    costo_reposicion_total_sugerido: float


@dataclass(frozen=True)
class ExcelExportDTO:
    """Immutable in-memory Excel export payload."""

    content: bytes
    filename: str
    media_type: str
