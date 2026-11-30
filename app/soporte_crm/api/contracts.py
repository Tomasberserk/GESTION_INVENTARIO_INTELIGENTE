"""Immutable DTO contracts exposed by soporte_crm."""
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID


@dataclass(frozen=True)
class TicketMessageDTO:
    """Immutable support message snapshot."""

    id: UUID
    remitente_rol: str
    remitente_email: str
    mensaje: str
    created_at: datetime


@dataclass(frozen=True)
class TicketSummaryDTO:
    """Immutable summary of a customer support ticket."""

    id: UUID
    empresa_id: UUID
    asunto: str
    estado: str
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class TicketDetailDTO:
    """Immutable full support ticket including its message thread."""

    id: UUID
    empresa_id: UUID
    asunto: str
    estado: str
    created_at: datetime
    updated_at: datetime
    mensajes: tuple[TicketMessageDTO, ...]


@dataclass(frozen=True)
class UpgradeRequestDTO:
    """Immutable acknowledgement for a Plan Pro upgrade request."""

    mensaje: str
    ticket_id: UUID


@dataclass(frozen=True)
class MessageAckDTO:
    """Immutable acknowledgement for a support ticket reply."""

    mensaje: str
