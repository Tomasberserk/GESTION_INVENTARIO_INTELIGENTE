"""Internal orchestrator bridge, exception translation, and STT fallback for agente_ia."""
import copy
import os
import time
from typing import Any

from sqlalchemy.orm import Session

from app.agente_ia.api.contracts import (
    AgentProviderUnavailableError,
    AgentSessionUnavailableError,
    AgentTranscriptionDTO,
    AgentTurnResponseDTO,
)
from app.services.agente.agent_orchestrator import AgentOrchestrator
from app.services.agente.intent_provider import LLMProviderUnavailableError
from app.services.agente.session_store import SessionStoreUnavailableError

# Reusable internal orchestrator instance (stable adapter target for tests and runtime).
_orchestrator = AgentOrchestrator()


def _copy_mapping(value: Any) -> dict[str, Any] | None:
    """Return a defensive deep copy of a dictionary field or None."""
    if isinstance(value, dict):
        return copy.deepcopy(value)
    return None


async def process_turn(
    mensaje: str,
    current_user: Any,
    db: Session,
    conversation_id: str | None = None,
) -> AgentTurnResponseDTO:
    """Delegate natural-language turn processing, measure latency, and translate legacy errors."""
    t_total = time.perf_counter()
    try:
        raw = await _orchestrator.procesar_mensaje(
            mensaje=mensaje,
            current_user=current_user,
            db=db,
            conversation_id=conversation_id,
        )
    except SessionStoreUnavailableError as exc:
        raise AgentSessionUnavailableError() from exc
    except LLMProviderUnavailableError as exc:
        raise AgentProviderUnavailableError(
            provider=exc.provider,
            reason=exc.reason,
        ) from exc

    total_ms = int((time.perf_counter() - t_total) * 1000)
    print(f"[VOICE-BACKEND] /mensaje total_ms={total_ms} mensaje={mensaje[:50]!r}", flush=True)

    payload = raw if isinstance(raw, dict) else {}
    return AgentTurnResponseDTO(
        conversation_id=str(payload.get("conversation_id", "")),
        estado=str(payload.get("estado", "")),
        respuesta=str(payload.get("respuesta", "")),
        datos=_copy_mapping(payload.get("datos")),
        clarification=_copy_mapping(payload.get("clarification")),
        command_id=payload.get("command_id"),
        preview=_copy_mapping(payload.get("preview")),
        resultado=_copy_mapping(payload.get("resultado")),
        idempotente=bool(payload.get("idempotente", False)),
        tiempos={"total_ms": total_ms, "fuente": "backend"},
    )


def transcribe_audio(
    audio_bytes: bytes,
    filename: str | None = None,
    content_type: str | None = None,
) -> AgentTranscriptionDTO:
    """Transcribe mobile audio bytes in memory (Groq Whisper -> Google Gemini -> empty string)."""
    print(
        "[VOICE-STT] AUDIO_RECEIVED",
        {
            "filename": filename,
            "content_type": content_type,
            "size": len(audio_bytes) if audio_bytes else 0,
        },
        flush=True,
    )

    if not audio_bytes or len(audio_bytes) < 100:
        print("[VOICE-STT] TRANSCRIPTION_RESULT", repr(""), flush=True)
        return AgentTranscriptionDTO(texto="")

    text = ""

    # 1. Intentar con Groq Whisper si está disponible (ultra-rápido ~150ms)
    groq_key = os.getenv("GROQ_API_KEY")
    if groq_key:
        try:
            from groq import Groq

            client = Groq(api_key=groq_key)
            transcription = client.audio.transcriptions.create(
                file=(filename or "voz.webm", audio_bytes),
                model="whisper-large-v3",
                language="es",
            )
            text = transcription.text.strip()
            print("[VOICE-STT] TRANSCRIPTION_RESULT (Groq Whisper):", repr(text), flush=True)
            return AgentTranscriptionDTO(texto=text)
        except Exception as exc:
            print("[VOICE-STT] ERROR en Groq Whisper:", exc, flush=True)
    else:
        print("[VOICE-STT] Groq no configurado (GROQ_API_KEY no presente)", flush=True)

    # 2. Fallback con Google Gemini (usando GOOGLE_API_KEY o GEMINI_API_KEY)
    google_key = os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY")
    if google_key:
        try:
            import google.generativeai as genai

            genai.configure(api_key=google_key)
            gemini_model_name = os.getenv("GEMINI_MODEL", "gemini-3.6-flash")
            model = genai.GenerativeModel(gemini_model_name)
            response = model.generate_content([
                (
                    "Transcribe de forma literal y exacta en español este audio de un tendero "
                    "colombiano. Devuelve ÚNICAMENTE el texto transcrito, sin explicaciones ni comillas."
                ),
                {"mime_type": content_type or "audio/webm", "data": audio_bytes},
            ])
            text = (response.text or "").strip()
            print("[VOICE-STT] TRANSCRIPTION_RESULT (Google Gemini):", repr(text), flush=True)
            return AgentTranscriptionDTO(texto=text)
        except Exception as exc:
            print("[VOICE-STT] ERROR en Google Gemini STT:", exc, flush=True)
    else:
        print(
            "[VOICE-STT] Google Gemini no configurado (falta GOOGLE_API_KEY / GEMINI_API_KEY)",
            flush=True,
        )

    print("[VOICE-STT] TRANSCRIPTION_RESULT", repr(text), flush=True)
    return AgentTranscriptionDTO(texto="")
