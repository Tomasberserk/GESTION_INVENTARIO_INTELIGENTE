"""HTTP router for SuperAdmin company and support administration."""
import os
import secrets
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from app.auth_tenancy.api import AuthTenancyFacade
from app.database import get_db
from app.schemas.soporte import (
    ActualizarEstado,
    ActualizarPlan,
    ActualizarTrial,
    EmpresaAdminOut,
    TicketListOut,
    TicketResponder,
)
from app.soporte_crm.api import SoporteCrmFacade

router = APIRouter(prefix="/superadmin", tags=["SuperAdmin"])


def _check_superadmin(x_superadmin_key: str = Header(default=None, alias="x-superadmin-key")):
    """
    Validate the SuperAdmin key on every request using constant-time comparison.
    """
    key = os.getenv("SUPERADMIN_KEY")
    if not key or not x_superadmin_key or not secrets.compare_digest(x_superadmin_key, key):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Clave de superadmin inválida",
        )


@router.get("/empresas", response_model=list[EmpresaAdminOut])
def listar_empresas(
    db: Session = Depends(get_db),
    _: None = Depends(_check_superadmin),
):
    """
    Lista todas las empresas con estadísticas básicas.
    Requiere header x-superadmin-key.
    Optimizado: usa GROUP BY en vez de N+1 queries.
    """
    return AuthTenancyFacade.listar_empresas_admin(db=db)


@router.put("/empresas/{empresa_id}/trial")
def actualizar_trial(
    empresa_id: UUID,
    data: ActualizarTrial,
    db: Session = Depends(get_db),
    _: None = Depends(_check_superadmin),
):
    """
    Actualiza la fecha de expiración del trial de una empresa.
    """
    empresa = AuthTenancyFacade.actualizar_trial_admin(
        empresa_id=empresa_id,
        trial_expires_at=data.trial_expires_at,
        db=db,
    )
    return {"mensaje": "Trial actualizado", "trial_expires_at": empresa.trial_expires_at}


@router.put("/empresas/{empresa_id}/status")
def actualizar_estado(
    empresa_id: UUID,
    data: ActualizarEstado,
    db: Session = Depends(get_db),
    _: None = Depends(_check_superadmin),
):
    """
    Actualiza el estado is_active de una empresa.
    """
    empresa = AuthTenancyFacade.actualizar_estado_admin(
        empresa_id=empresa_id,
        is_active=data.is_active,
        db=db,
    )
    return {"mensaje": "Estado actualizado", "is_active": empresa.is_active}


@router.put("/empresas/{empresa_id}/plan")
def actualizar_plan(
    empresa_id: UUID,
    data: ActualizarPlan,
    db: Session = Depends(get_db),
    _: None = Depends(_check_superadmin),
):
    """
    Cambia el plan de una empresa (basic / medium / premium).
    Activa/desactiva los módulos ERP en el frontend automáticamente.
    """
    empresa = AuthTenancyFacade.actualizar_plan_admin(
        empresa_id=empresa_id,
        plan=data.plan,
        db=db,
    )
    return {"mensaje": "Plan actualizado", "plan": empresa.plan}


@router.get("/tickets", response_model=list[TicketListOut])
def listar_todos_tickets(
    db: Session = Depends(get_db),
    _: None = Depends(_check_superadmin),
):
    """
    Lista todos los tickets de soporte activos (soft delete).
    """
    return SoporteCrmFacade.listar_todos_tickets(db=db)


@router.delete("/empresas/{empresa_id}", status_code=status.HTTP_204_NO_CONTENT)
def eliminar_empresa(
    empresa_id: UUID,
    db: Session = Depends(get_db),
    _: None = Depends(_check_superadmin),
):
    AuthTenancyFacade.desactivar_empresa_admin(empresa_id=empresa_id, db=db)


@router.post("/tickets/{ticket_id}/responder")
def responder_ticket(
    ticket_id: UUID,
    data: TicketResponder,
    db: Session = Depends(get_db),
    _: None = Depends(_check_superadmin),
):
    """
    Responde un ticket de soporte desde el superadmin.
    Registra el mensaje como SUPERADMIN y marca el ticket como RESPONDIDO.
    """
    resultado = SoporteCrmFacade.responder_ticket_superadmin(
        ticket_id=ticket_id,
        data=data,
        db=db,
    )
    return {"mensaje": resultado.mensaje}
