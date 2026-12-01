"""Public facade for agente_ia bounded context."""
from typing import Any

from sqlalchemy.orm import Session

from app.agente_ia.api.contracts import AgentTranscriptionDTO, AgentTurnResponseDTO
from app.agente_ia.internal import service as _internal_service


class AgenteIaFacade:
    """Public entry point for conversational AI agent turns and mobile STT fallback."""

    @staticmethod
    async def procesar_turno(
        mensaje: str,
        current_user: Any,
        db: Session,
        conversation_id: str | None = None,
    ) -> AgentTurnResponseDTO:
        """Execute a conversational turn in the AI agent state machine."""
        return await _internal_service.process_turn(
            mensaje=mensaje,
            current_user=current_user,
            db=db,
            conversation_id=conversation_id,
        )

    @staticmethod
    def transcribir_audio(
        audio_bytes: bytes,
        filename: str | None = None,
        content_type: str | None = None,
    ) -> AgentTranscriptionDTO:
        """Transcribe uploaded audio bytes in memory without persisting files."""
        return _internal_service.transcribe_audio(
            audio_bytes=audio_bytes,
            filename=filename,
            content_type=content_type,
        )
