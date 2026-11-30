"""Internal support ticket operations."""
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app import models
from app.auth_tenancy.api.facade import AuthTenancyFacade
from app.schemas.soporte import TicketCrear, TicketResponder
from app.soporte_crm.api.contracts import (
    MessageAckDTO,
    TicketDetailDTO,
    TicketMessageDTO,
    TicketSummaryDTO,
    UpgradeRequestDTO,
)


def _enum_str(value: object) -> str:
    return value.value if hasattr(value, "value") else str(value)


def _to_ticket_message(row: models.SoporteMensaje) -> TicketMessageDTO:
    return TicketMessageDTO(
        id=row.id,
        remitente_rol=_enum_str(row.remitente_rol),
        remitente_email=row.remitente_email,
        mensaje=row.mensaje,
        created_at=row.created_at,
    )


def _to_ticket_summary(row: models.SoporteTicket) -> TicketSummaryDTO:
    return TicketSummaryDTO(
        id=row.id,
        empresa_id=row.empresa_id,
        asunto=row.asunto,
        estado=_enum_str(row.estado),
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _to_ticket_detail(row: models.SoporteTicket) -> TicketDetailDTO:
    return TicketDetailDTO(
        id=row.id,
        empresa_id=row.empresa_id,
        asunto=row.asunto,
        estado=_enum_str(row.estado),
        created_at=row.created_at,
        updated_at=row.updated_at,
        mensajes=tuple(_to_ticket_message(m) for m in row.mensajes),
    )


def create_ticket(
    empresa_id: UUID,
    usuario_id: UUID,
    usuario_email: str,
    data: TicketCrear,
    db: Session,
) -> TicketDetailDTO:
    """Create a support ticket and its initial customer message for an active company."""
    AuthTenancyFacade.ensure_active_company(empresa_id=empresa_id, db=db)

    ticket = models.SoporteTicket(
        empresa_id=empresa_id,
        usuario_id=usuario_id,
        asunto=data.asunto,
        is_active=True,
    )
    db.add(ticket)
    db.flush()

    primer_mensaje = models.SoporteMensaje(
        ticket_id=ticket.id,
        remitente_rol=models.RemitenteRol.USUARIO,
        remitente_email=usuario_email,
        mensaje=data.mensaje,
    )
    db.add(primer_mensaje)
    db.commit()
    db.refresh(ticket)
    return _to_ticket_detail(ticket)


def list_active_tickets_for_company(empresa_id: UUID, db: Session) -> list[TicketSummaryDTO]:
    """Return active support tickets for a given company ordered by latest update."""
    rows = (
        db.query(models.SoporteTicket)
        .filter(
            models.SoporteTicket.empresa_id == empresa_id,
            models.SoporteTicket.is_active.is_(True),
        )
        .order_by(models.SoporteTicket.updated_at.desc())
        .all()
    )
    return [_to_ticket_summary(row) for row in rows]


def get_ticket_detail_or_404(
    ticket_id: UUID,
    empresa_id: UUID,
    db: Session,
) -> TicketDetailDTO:
    """Return a single active ticket with messages scoped to the caller's tenant."""
    ticket = (
        db.query(models.SoporteTicket)
        .filter(
            models.SoporteTicket.id == ticket_id,
            models.SoporteTicket.empresa_id == empresa_id,
            models.SoporteTicket.is_active.is_(True),
        )
        .first()
    )
    if not ticket:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ticket no encontrado")
    return _to_ticket_detail(ticket)


def request_pro_upgrade(
    empresa_id: UUID,
    usuario_id: UUID,
    usuario_email: str,
    db: Session,
) -> UpgradeRequestDTO:
    """Create an idempotent Plan Pro upgrade ticket for an active company."""
    empresa = AuthTenancyFacade.ensure_active_company(empresa_id=empresa_id, db=db)

    ticket_existente = (
        db.query(models.SoporteTicket)
        .filter(
            models.SoporteTicket.empresa_id == empresa_id,
            models.SoporteTicket.asunto.ilike("%Solicitud de upgrade%"),
            models.SoporteTicket.estado != models.EstadoTicket.CERRADO,
            models.SoporteTicket.is_active.is_(True),
        )
        .first()
    )
    if ticket_existente:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="El upgrade ya fue solicitado. El equipo de soporte revisará tu caso.",
        )

    ticket = models.SoporteTicket(
        empresa_id=empresa_id,
        usuario_id=usuario_id,
        asunto="Solicitud de upgrade a Plan Pro (Gestión Inteligente IA)",
        is_active=True,
    )
    db.add(ticket)
    db.flush()

    mensaje = models.SoporteMensaje(
        ticket_id=ticket.id,
        remitente_rol=models.RemitenteRol.USUARIO,
        remitente_email=usuario_email,
        mensaje=(
            f"Hola, soy {usuario_email} de la empresa {empresa.nombre_comercial}. "
            "Me interesa activar el Plan Pro con Gestión Inteligente (Asistente de Voz y Chatbot IA). "
            "Por favor contáctenme para la activación y configuración de mi negocio."
        ),
    )
    db.add(mensaje)
    db.commit()

    return UpgradeRequestDTO(
        mensaje="Solicitud enviada. El equipo revisará tu caso pronto.",
        ticket_id=ticket.id,
    )


def reply_ticket_as_user(
    ticket_id: UUID,
    empresa_id: UUID,
    usuario_email: str,
    data: TicketResponder,
    db: Session,
) -> MessageAckDTO:
    """Append a tenant user reply to an open active ticket and mark it ABIERTO."""
    AuthTenancyFacade.ensure_active_company(empresa_id=empresa_id, db=db)

    ticket = (
        db.query(models.SoporteTicket)
        .filter(
            models.SoporteTicket.id == ticket_id,
            models.SoporteTicket.empresa_id == empresa_id,
            models.SoporteTicket.is_active.is_(True),
        )
        .first()
    )
    if not ticket:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ticket no encontrado")
    if ticket.estado == models.EstadoTicket.CERRADO:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El ticket está cerrado",
        )

    mensaje = models.SoporteMensaje(
        ticket_id=ticket_id,
        remitente_rol=models.RemitenteRol.USUARIO,
        remitente_email=usuario_email,
        mensaje=data.mensaje,
    )
    ticket.estado = models.EstadoTicket.ABIERTO
    db.add(mensaje)
    db.commit()
    return MessageAckDTO(mensaje="Respuesta enviada")


def list_all_active_tickets(db: Session) -> list[TicketSummaryDTO]:
    """Return all active support tickets across tenants ordered by latest update."""
    rows = (
        db.query(models.SoporteTicket)
        .filter(models.SoporteTicket.is_active.is_(True))
        .order_by(models.SoporteTicket.updated_at.desc())
        .all()
    )
    return [_to_ticket_summary(row) for row in rows]


def reply_ticket_as_superadmin(
    ticket_id: UUID,
    data: TicketResponder,
    db: Session,
) -> MessageAckDTO:
    """Append a superadmin reply to an active ticket and mark it RESPONDIDO."""
    ticket = (
        db.query(models.SoporteTicket)
        .filter(
            models.SoporteTicket.id == ticket_id,
            models.SoporteTicket.is_active.is_(True),
        )
        .first()
    )
    if not ticket:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ticket no encontrado")

    mensaje = models.SoporteMensaje(
        ticket_id=ticket_id,
        remitente_rol=models.RemitenteRol.SUPERADMIN,
        remitente_email="soporte@gestionneiva.com",
        mensaje=data.mensaje,
    )
    ticket.estado = models.EstadoTicket.RESPONDIDO
    db.add(mensaje)
    db.commit()
    return MessageAckDTO(mensaje="Respuesta enviada")
