"""Public facade for soporte_crm bounded context."""
from uuid import UUID

from sqlalchemy.orm import Session

from app.schemas.soporte import TicketCrear, TicketResponder
from app.soporte_crm.api.contracts import (
    MessageAckDTO,
    TicketDetailDTO,
    TicketSummaryDTO,
    UpgradeRequestDTO,
)
from app.soporte_crm.internal import service as _internal_service


class SoporteCrmFacade:
    """Public entry point for customer and superadmin support operations."""

    @staticmethod
    def crear_ticket(
        empresa_id: UUID,
        usuario_id: UUID,
        usuario_email: str,
        data: TicketCrear,
        db: Session,
    ) -> TicketDetailDTO:
        """Create a support ticket with its initial user message."""
        return _internal_service.create_ticket(
            empresa_id=empresa_id,
            usuario_id=usuario_id,
            usuario_email=usuario_email,
            data=data,
            db=db,
        )

    @staticmethod
    def listar_tickets_empresa(empresa_id: UUID, db: Session) -> list[TicketSummaryDTO]:
        """Return active ticket summaries for the specified tenant."""
        return _internal_service.list_active_tickets_for_company(empresa_id=empresa_id, db=db)

    @staticmethod
    def obtener_ticket(
        ticket_id: UUID,
        empresa_id: UUID,
        db: Session,
    ) -> TicketDetailDTO:
        """Return a tenant-scoped active ticket with all messages or raise 404."""
        return _internal_service.get_ticket_detail_or_404(
            ticket_id=ticket_id,
            empresa_id=empresa_id,
            db=db,
        )

    @staticmethod
    def solicitar_upgrade_pro(
        empresa_id: UUID,
        usuario_id: UUID,
        usuario_email: str,
        db: Session,
    ) -> UpgradeRequestDTO:
        """Create an idempotent Plan Pro upgrade ticket or raise 409/404."""
        return _internal_service.request_pro_upgrade(
            empresa_id=empresa_id,
            usuario_id=usuario_id,
            usuario_email=usuario_email,
            db=db,
        )

    @staticmethod
    def responder_ticket_usuario(
        ticket_id: UUID,
        empresa_id: UUID,
        usuario_email: str,
        data: TicketResponder,
        db: Session,
    ) -> MessageAckDTO:
        """Add a tenant user reply to an open active ticket."""
        return _internal_service.reply_ticket_as_user(
            ticket_id=ticket_id,
            empresa_id=empresa_id,
            usuario_email=usuario_email,
            data=data,
            db=db,
        )

    @staticmethod
    def listar_todos_tickets(db: Session) -> list[TicketSummaryDTO]:
        """Return all active support tickets across tenants for superadmin review."""
        return _internal_service.list_all_active_tickets(db=db)

    @staticmethod
    def responder_ticket_superadmin(
        ticket_id: UUID,
        data: TicketResponder,
        db: Session,
    ) -> MessageAckDTO:
        """Add a superadmin reply to an active support ticket."""
        return _internal_service.reply_ticket_as_superadmin(
            ticket_id=ticket_id,
            data=data,
            db=db,
        )
