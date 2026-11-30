"""HTTP router for tenant customer support tickets."""
from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import get_current_user
from app.schemas.soporte import TicketCrear, TicketListOut, TicketOut, TicketResponder
from app.soporte_crm.api import SoporteCrmFacade

router = APIRouter(prefix="/soporte", tags=["Soporte"])


@router.post("/tickets", status_code=status.HTTP_201_CREATED, response_model=TicketOut)
def crear_ticket(
    data: TicketCrear,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """
    Crea un nuevo ticket de soporte con el mensaje inicial del usuario.
    Registra automáticamente el primer mensaje asociado al ticket.
    """
    return SoporteCrmFacade.crear_ticket(
        empresa_id=current_user.empresa_id,
        usuario_id=current_user.id,
        usuario_email=current_user.email,
        data=data,
        db=db,
    )


@router.get("/tickets", response_model=list[TicketListOut])
def listar_tickets(
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """
    Lista todos los tickets de la empresa del usuario actual.
    Ordena por fecha de actualización descendente.
    Solo devuelve tickets activos (soft delete).
    """
    return SoporteCrmFacade.listar_tickets_empresa(
        empresa_id=current_user.empresa_id,
        db=db,
    )


@router.get("/tickets/{ticket_id}", response_model=TicketOut)
def obtener_ticket(
    ticket_id: UUID,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """
    Obtiene un ticket específico con todos sus mensajes.
    El usuario solo puede ver tickets de su propia empresa.
    """
    return SoporteCrmFacade.obtener_ticket(
        ticket_id=ticket_id,
        empresa_id=current_user.empresa_id,
        db=db,
    )


@router.post("/solicitar-upgrade", status_code=status.HTTP_201_CREATED)
def solicitar_upgrade_pro(
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """
    Solicita el upgrade a Plan Pro (Gestión Inteligente IA).
    Crea un ticket de soporte automático para el superadmin.
    Idempotente: devuelve 409 si ya fue solicitado.
    """
    resultado = SoporteCrmFacade.solicitar_upgrade_pro(
        empresa_id=current_user.empresa_id,
        usuario_id=current_user.id,
        usuario_email=current_user.email,
        db=db,
    )
    return {"mensaje": resultado.mensaje, "ticket_id": resultado.ticket_id}


@router.post("/tickets/{ticket_id}/responder")
def responder_ticket(
    ticket_id: UUID,
    data: TicketResponder,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """
    Añade una respuesta del usuario a un ticket de soporte.
    No permite responder tickets cerrados.
    """
    resultado = SoporteCrmFacade.responder_ticket_usuario(
        ticket_id=ticket_id,
        empresa_id=current_user.empresa_id,
        usuario_email=current_user.email,
        data=data,
        db=db,
    )
    return {"mensaje": resultado.mensaje}
