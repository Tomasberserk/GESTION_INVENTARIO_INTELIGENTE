"""HTTP router for financial summaries and on-demand Excel sales exports."""
import io
from dataclasses import asdict
from datetime import date
from typing import Literal, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import get_current_user_admin
from app.reportes_analytics.api import ReportesFacade

router = APIRouter(prefix="/reportes", tags=["Reportes"])


@router.get("/ventas/excel/{empresa_id}")
def exportar_ventas_excel(
    empresa_id: UUID,
    periodo: Optional[Literal["dia", "semana", "mes", "anio"]] = Query(default=None),
    fecha: Optional[date] = Query(default=None),
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user_admin),
):
    """Stream an on-demand Excel report of tenant sales filtered by optional period/date."""
    export = ReportesFacade.exportar_ventas_excel(
        empresa_id=empresa_id,
        current_empresa_id=current_user.empresa_id,
        db=db,
        periodo=periodo,
        fecha=fecha,
    )
    return StreamingResponse(
        io.BytesIO(export.content),
        media_type=export.media_type,
        headers={
            "Content-Disposition": f"attachment; filename={export.filename}",
        },
    )


@router.get("/financieros/{empresa_id}")
def obtener_resumen_financiero(
    empresa_id: UUID,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user_admin),
):
    """Return the six-metric financial summary for the authorized tenant."""
    resumen = ReportesFacade.obtener_resumen_financiero(
        empresa_id=empresa_id,
        current_empresa_id=current_user.empresa_id,
        db=db,
    )
    return asdict(resumen)
