"""Router HTTP para el Agente Inteligente de Gestión Neiva.

Expone los endpoints HTTP delgados delegando la orquestación conversacional y
la transcripción de audio exclusivamente a AgenteIaFacade.
"""
from dataclasses import asdict
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.agente_ia.api import (
    AgenteIaFacade,
    AgentProviderUnavailableError,
    AgentSessionUnavailableError,
)
from app.database import get_db
from app.dependencies import require_pro_entitlement

router = APIRouter(prefix="/agente", tags=["Agente IA"])


class MensajeAgenteEntrada(BaseModel):
    mensaje: str = Field(..., min_length=1, description="Texto o comando del usuario")
    conversation_id: str | None = Field(
        None,
        description="ID de conversación opcional para contexto continuo",
    )


class MensajeAgenteRespuesta(BaseModel):
    conversation_id: str
    estado: str
    respuesta: str
    datos: dict[str, Any] | None = None
    clarification: dict[str, Any] | None = None
    command_id: str | None = None
    preview: dict[str, Any] | None = None
    resultado: dict[str, Any] | None = None
    idempotente: bool = False
    # Medición de latencias por fase: el frontend la loguea para diagnóstico.
    tiempos: dict[str, Any] | None = None


@router.post(
    "/mensaje",
    response_model=MensajeAgenteRespuesta,
    status_code=status.HTTP_200_OK,
    summary="Enviar mensaje al Agente Inteligente",
)
async def enviar_mensaje(
    payload: MensajeAgenteEntrada,
    db: Session = Depends(get_db),
    current_user=Depends(require_pro_entitlement),
):
    """Procesa un comando en lenguaje natural, manteniendo sesión y FSM."""
    try:
        dto = await AgenteIaFacade.procesar_turno(
            mensaje=payload.mensaje,
            current_user=current_user,
            db=db,
            conversation_id=payload.conversation_id,
        )
        return asdict(dto)
    except AgentSessionUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=exc.detail,
        ) from exc
    except AgentProviderUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=exc.to_http_detail(),
        ) from exc


@router.post(
    "/transcribir-audio",
    status_code=status.HTTP_200_OK,
    summary="Transcribir fragmento de audio (fallback para navegadores móviles)",
)
async def transcribir_audio(
    audio: UploadFile = File(...),
    current_user=Depends(require_pro_entitlement),
):
    """Fallback STT: recibe audio en formato Opus/WebM y devuelve el texto transcrito."""
    audio_bytes = await audio.read()
    dto = AgenteIaFacade.transcribir_audio(
        audio_bytes=audio_bytes,
        filename=audio.filename,
        content_type=audio.content_type,
    )
    return {"texto": dto.texto}
