"""Immutable DTO contracts and public availability errors exposed by agente_ia."""
from dataclasses import dataclass
from typing import Any

DEFAULT_SESSION_UNAVAILABLE_MESSAGE = (
    "El servicio de sesiones del agente está temporalmente no disponible. "
    "Intente de nuevo en unos segundos."
)
DEFAULT_PROVIDER_UNAVAILABLE_MESSAGE = (
    "El servicio de inteligencia artificial no se encuentra disponible "
    "en este momento. Por favor intente nuevamente."
)


class AgentSessionUnavailableError(RuntimeError):
    """Public error raised when the agent conversation session store is unavailable."""

    def __init__(self, detail: str = DEFAULT_SESSION_UNAVAILABLE_MESSAGE) -> None:
        self.detail = detail
        super().__init__(detail)


class AgentProviderUnavailableError(RuntimeError):
    """Public error raised when the underlying LLM infrastructure is unavailable."""

    def __init__(
        self,
        provider: str,
        message: str = DEFAULT_PROVIDER_UNAVAILABLE_MESSAGE,
        code: str = "LLM_PROVIDER_UNAVAILABLE",
        reason: str | None = None,
    ) -> None:
        self.provider = provider
        self.message = message
        self.code = code
        self.reason = reason
        super().__init__(f"{code} ({provider}): {reason or message}")

    def to_http_detail(self) -> dict[str, Any]:
        """Serialize the error into the public HTTP 503 detail payload."""
        return {
            "code": self.code,
            "message": self.message,
            "provider": self.provider,
        }


@dataclass(frozen=True)
class AgentTurnResponseDTO:
    """Immutable response contract for a conversational agent turn."""

    conversation_id: str
    estado: str
    respuesta: str
    datos: dict[str, Any] | None = None
    clarification: dict[str, Any] | None = None
    command_id: str | None = None
    preview: dict[str, Any] | None = None
    resultado: dict[str, Any] | None = None
    idempotente: bool = False
    tiempos: dict[str, Any] | None = None


@dataclass(frozen=True)
class AgentTranscriptionDTO:
    """Immutable audio transcription result."""

    texto: str
