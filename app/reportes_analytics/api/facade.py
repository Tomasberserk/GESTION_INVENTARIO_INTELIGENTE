"""Public facade for reportes_analytics bounded context."""
from datetime import date
from uuid import UUID

from sqlalchemy.orm import Session

from app.reportes_analytics.api.contracts import (
    DailyMetricsDTO,
    DashboardSummaryDTO,
    ExcelExportDTO,
    FinancialSummaryDTO,
    PeriodoReporte,
)
from app.reportes_analytics.internal import service as _internal_service


class ReportesFacade:
    """Public entry point for dashboard, financial analytics, and Excel exports."""

    @staticmethod
    def construir_resumen_diario(
        empresa_id: UUID,
        ventas_hoy: int,
        ingresos_hoy: float,
    ) -> DailyMetricsDTO:
        """Return an immutable DailyMetricsDTO snapshot."""
        return _internal_service.get_daily_summary(
            empresa_id=empresa_id,
            ventas_hoy=ventas_hoy,
            ingresos_hoy=ingresos_hoy,
        )

    @staticmethod
    def construir_dashboard(
        empresa_id: UUID,
        current_empresa_id: UUID,
        db: Session,
    ) -> DashboardSummaryDTO:
        """Return immutable dashboard projection for the authorized tenant."""
        return _internal_service.build_dashboard(
            empresa_id=empresa_id,
            current_empresa_id=current_empresa_id,
            db=db,
        )

    @staticmethod
    def obtener_resumen_financiero(
        empresa_id: UUID,
        current_empresa_id: UUID,
        db: Session,
    ) -> FinancialSummaryDTO:
        """Return immutable financial summary metrics for the authorized tenant."""
        return _internal_service.get_financial_summary(
            empresa_id=empresa_id,
            current_empresa_id=current_empresa_id,
            db=db,
        )

    @staticmethod
    def exportar_ventas_excel(
        empresa_id: UUID,
        current_empresa_id: UUID,
        db: Session,
        periodo: PeriodoReporte | None = None,
        fecha: date | str | None = None,
    ) -> ExcelExportDTO:
        """Generate an immutable in-memory Excel export for the authorized tenant."""
        return _internal_service.export_sales_excel(
            empresa_id=empresa_id,
            current_empresa_id=current_empresa_id,
            db=db,
            periodo=periodo,
            fecha=fecha,
        )
