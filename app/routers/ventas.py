"""POS sales HTTP routes routed exclusively through VentasFacade."""
from datetime import datetime
from typing import Any, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import get_current_user, get_current_user_admin
from app.pos_ventas.api import VentasFacade
from app.schemas.venta import VentaCrear, VentaRespuesta, VentaResumen

router = APIRouter(prefix="/ventas", tags=["Ventas"])


@router.get("/actividad", response_model=list[VentaRespuesta])
@router.get("/actividad-hoy", response_model=list[VentaRespuesta])
def actividad_ventas(
    fecha: Optional[str] = Query(
        None,
        description="Commercial date YYYY-MM-DD (America/Bogota). Defaults to today.",
    ),
    usuario_id: Optional[UUID] = Query(None, description="Filter by seller user ID"),
    page: int = Query(1, ge=1, description="Page number (1-indexed)"),
    limit: int = Query(100, ge=1, le=100, description="Items per page (max 100)"),
    db: Session = Depends(get_db),
    current_user: Any = Depends(get_current_user_admin),
):
    """
    Chronological timeline of sales for a commercial day in Colombia.
    Accessible only by company administrators.
    """
    items = VentasFacade.obtener_actividad_ventas(
        empresa_id=current_user.empresa_id,
        db=db,
        fecha=fecha,
        usuario_id=usuario_id,
    )
    offset = (page - 1) * limit
    return items[offset : offset + limit]


@router.post("/{empresa_id}", response_model=VentaResumen, status_code=status.HTTP_201_CREATED)
def registrar_venta(
    empresa_id: UUID,
    data: VentaCrear,
    db: Session = Depends(get_db),
    current_user: Any = Depends(get_current_user),
):
    sale_dto = VentasFacade.registrar_venta_atomica(
        empresa_id=empresa_id,
        data=data,
        current_user=current_user,
        db=db,
    )
    return VentaResumen(
        mensaje=sale_dto.mensaje,
        total=sale_dto.total,
        venta_id=sale_dto.venta_id,
    )


@router.get("/{empresa_id}", response_model=list[VentaRespuesta])
def listar_ventas(
    empresa_id: UUID,
    fecha_inicio: Optional[datetime] = Query(
        None,
        description="ISO datetime — ej: 2026-05-01T00:00:00Z",
    ),
    fecha_fin: Optional[datetime] = Query(
        None,
        description="ISO datetime — ej: 2026-05-12T23:59:59Z",
    ),
    db: Session = Depends(get_db),
    current_user: Any = Depends(get_current_user),
):
    return VentasFacade.listar_ventas_empresa(
        empresa_id=empresa_id,
        current_empresa_id=current_user.empresa_id,
        db=db,
        fecha_inicio=fecha_inicio,
        fecha_fin=fecha_fin,
    )
