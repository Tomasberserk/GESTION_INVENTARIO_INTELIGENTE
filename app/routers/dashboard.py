"""HTTP router for tenant dashboard analytics."""
from dataclasses import asdict
from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import get_current_user_admin
from app.reportes_analytics.api import ReportesFacade
from app.schemas.dashboard import DashboardRespuesta

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])


@router.get("/{empresa_id}", response_model=DashboardRespuesta)
def resumen_dashboard(
    empresa_id: UUID,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user_admin),
):
    """Return commercial-day KPIs, inventory alerts, top products, and trial status."""
    dto = ReportesFacade.construir_dashboard(
        empresa_id=empresa_id,
        current_empresa_id=current_user.empresa_id,
        db=db,
    )
    return {
        "ventas_hoy": dto.ventas_hoy,
        "ingresos_hoy": dto.ingresos_hoy,
        "total_productos": dto.total_productos,
        "stock_bajo": [asdict(item) for item in dto.stock_bajo],
        "top_productos": [asdict(item) for item in dto.top_productos],
        "alertas_vencimiento": [asdict(item) for item in dto.alertas_vencimiento],
        "dias_trial_restantes": dto.dias_trial_restantes,
        "plan": dto.plan,
    }
