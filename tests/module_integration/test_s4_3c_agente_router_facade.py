"""TDD architectural and behavioral tests for S4-3C (agente router -> AgenteIaFacade)."""
import ast
import sys
import tempfile
import types
import uuid
from dataclasses import FrozenInstanceError, is_dataclass
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from app.agente_ia import api as agente_api
from app.agente_ia.api import AgenteIaFacade, AgentTurnResponseDTO
from app.agente_ia.internal import service as agente_internal_service
from app.services.agente.intent_provider import LLMProviderUnavailableError
from app.services.agente.session_store import SessionStoreUnavailableError

REPO_ROOT = Path(__file__).resolve().parents[2]


def _register_pro_admin(client, suffix: str) -> dict[str, str]:
    email = f"s43c_{suffix}_{uuid.uuid4().hex[:6]}@example.com"
    resp = client.post(
        "/api/v1/auth/registro-completo",
        json={
            "nombre_comercial": f"Tienda S43C {suffix}",
            "nit_o_cedula": f"945-{uuid.uuid4().hex[:8]}",
            "email": email,
            "password": "Password123!",
            "rol": "admin",
        },
    )
    assert resp.status_code == 201, resp.text
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


# =============================================================================
# 1. Architectural AST Guard
# =============================================================================


def test_agente_router_has_no_forbidden_imports_orm_or_orchestrator():
    """app/routers/agente.py must only call AgenteIaFacade with zero ORM, services, os, or SDKs."""
    router_path = REPO_ROOT / "app" / "routers" / "agente.py"
    source = router_path.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(router_path))

    forbidden_db_methods = {"query", "add", "commit", "delete", "flush", "execute"}
    forbidden_roots = {"os", "groq", "google"}
    imports_facade = False

    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            mod = node.module
            root = mod.split(".")[0]
            assert root not in forbidden_roots, f"agente.py must not import {mod}"
            assert mod != "app.models" and not mod.startswith("app.models."), (
                f"agente.py must not import {mod}"
            )
            assert not mod.startswith("app.services"), f"agente.py must not import {mod}"
            assert ".internal" not in mod, f"agente.py must not import internal module {mod}"
            if mod == "sqlalchemy" or mod.startswith("sqlalchemy."):
                assert mod == "sqlalchemy.orm" and [a.name for a in node.names] == ["Session"], (
                    f"agente.py may only import Session from sqlalchemy.orm, not {mod}"
                )
            if mod == "app":
                for alias in node.names:
                    assert alias.name != "models", "agente.py must not import app.models"
            if mod in {"app.agente_ia.api", "app.agente_ia.api.facade"}:
                if any(alias.name == "AgenteIaFacade" for alias in node.names):
                    imports_facade = True
        elif isinstance(node, ast.Import):
            for alias in node.names:
                name = alias.name
                root = name.split(".")[0]
                assert root not in forbidden_roots, f"agente.py must not import {name}"
                assert name != "app.models" and not name.startswith("app.models."), (
                    f"agente.py must not import {name}"
                )
                assert not name.startswith("app.services"), f"agente.py must not import {name}"
                assert ".internal" not in name, f"agente.py must not import internal module {name}"
        elif isinstance(node, ast.Name):
            assert node.id != "AgentOrchestrator", "agente.py must not reference AgentOrchestrator"
        elif isinstance(node, ast.Attribute):
            assert node.attr != "AgentOrchestrator", "agente.py must not reference AgentOrchestrator"
            if (
                isinstance(node.value, ast.Name)
                and node.value.id == "db"
                and node.attr in forbidden_db_methods
            ):
                pytest.fail(f"agente.py must not call db.{node.attr}()")

    assert imports_facade, "agente.py must import AgenteIaFacade from app.agente_ia.api"


# =============================================================================
# 2. Text Turn Contract, Optional Fields & 503 Error Translation
# =============================================================================


def test_mensaje_preserves_all_response_fields_and_frozen_public_dtos(client, monkeypatch):
    """All /mensaje fields flow unchanged through AgenteIaFacade using frozen DTOs."""
    for symbol in (
        "AgenteIaFacade",
        "AgentTurnResponseDTO",
        "AgentTranscriptionDTO",
        "AgentSessionUnavailableError",
        "AgentProviderUnavailableError",
    ):
        assert hasattr(agente_api, symbol), f"app.agente_ia.api missing {symbol}"

    assert hasattr(AgenteIaFacade, "procesar_turno")
    assert hasattr(AgenteIaFacade, "transcribir_audio")

    full_dto = AgentTurnResponseDTO(
        conversation_id="conv-full-001",
        estado="EXECUTED",
        respuesta="Venta registrada correctamente",
        datos={"producto": "Arroz Diana", "cantidad": 2},
        clarification={"pregunta": "Ninguna", "opciones": []},
        command_id="cmd-123",
        preview={"total": 9000.0},
        resultado={"venta_id": "v-999"},
        idempotente=True,
        tiempos={"total_ms": 37, "fuente": "backend"},
    )
    assert is_dataclass(full_dto)
    with pytest.raises(FrozenInstanceError):
        full_dto.estado = "IDLE"

    monkeypatch.setattr(AgenteIaFacade, "procesar_turno", AsyncMock(return_value=full_dto))

    headers = _register_pro_admin(client, "fields")
    resp = client.post(
        "/api/agente/mensaje",
        headers=headers,
        json={"mensaje": "Confirmo la venta", "conversation_id": "conv-full-001"},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json() == {
        "conversation_id": "conv-full-001",
        "estado": "EXECUTED",
        "respuesta": "Venta registrada correctamente",
        "datos": {"producto": "Arroz Diana", "cantidad": 2},
        "clarification": {"pregunta": "Ninguna", "opciones": []},
        "command_id": "cmd-123",
        "preview": {"total": 9000.0},
        "resultado": {"venta_id": "v-999"},
        "idempotente": True,
        "tiempos": {"total_ms": 37, "fuente": "backend"},
    }


def test_router_maps_public_session_unavailable_error_to_503(client, monkeypatch):
    """Public AgentSessionUnavailableError must map to exact HTTP 503 Spanish string."""
    err_cls = agente_api.AgentSessionUnavailableError
    monkeypatch.setattr(AgenteIaFacade, "procesar_turno", AsyncMock(side_effect=err_cls()))

    headers = _register_pro_admin(client, "sess503")
    resp = client.post(
        "/api/agente/mensaje",
        headers=headers,
        json={"mensaje": "Hola"},
    )
    assert resp.status_code == 503, resp.text
    assert resp.json()["detail"] == (
        "El servicio de sesiones del agente está temporalmente no disponible. "
        "Intente de nuevo en unos segundos."
    )


def test_router_maps_public_provider_unavailable_error_to_503(client, monkeypatch):
    """Public AgentProviderUnavailableError must map to exact HTTP 503 detail dictionary."""
    err_cls = agente_api.AgentProviderUnavailableError
    monkeypatch.setattr(
        AgenteIaFacade,
        "procesar_turno",
        AsyncMock(side_effect=err_cls(provider="groq", reason="timeout")),
    )

    headers = _register_pro_admin(client, "prov503")
    resp = client.post(
        "/api/agente/mensaje",
        headers=headers,
        json={"mensaje": "Hola"},
    )
    assert resp.status_code == 503, resp.text
    assert resp.json()["detail"] == {
        "code": "LLM_PROVIDER_UNAVAILABLE",
        "message": (
            "El servicio de inteligencia artificial no se encuentra disponible "
            "en este momento. Por favor intente nuevamente."
        ),
        "provider": "groq",
    }


@pytest.mark.asyncio
async def test_internal_adapter_translates_legacy_session_and_provider_errors(monkeypatch):
    """Internal adapter translates legacy session/provider errors into public module errors."""
    session_err_cls = agente_api.AgentSessionUnavailableError
    provider_err_cls = agente_api.AgentProviderUnavailableError

    monkeypatch.setattr(
        agente_internal_service._orchestrator,
        "procesar_mensaje",
        AsyncMock(side_effect=SessionStoreUnavailableError("redis down")),
    )
    with pytest.raises(session_err_cls):
        await AgenteIaFacade.procesar_turno(mensaje="Hola", current_user=object(), db=object())

    monkeypatch.setattr(
        agente_internal_service._orchestrator,
        "procesar_mensaje",
        AsyncMock(side_effect=LLMProviderUnavailableError(provider="gemini", reason="503")),
    )
    with pytest.raises(provider_err_cls) as exc_info:
        await AgenteIaFacade.procesar_turno(mensaje="Hola", current_user=object(), db=object())
    assert exc_info.value.provider == "gemini"


# =============================================================================
# 3. Mobile Audio Transcription Fallback Contracts
# =============================================================================


def test_transcription_under_100_bytes_returns_empty_string(client, monkeypatch):
    """Audio shorter than 100 bytes returns {'texto': ''} without calling any provider."""
    monkeypatch.setenv("GROQ_API_KEY", "should-not-be-used")
    monkeypatch.setenv("GOOGLE_API_KEY", "should-not-be-used")

    dto = AgenteIaFacade.transcribir_audio(b"a" * 50, "voz.webm", "audio/webm")
    assert is_dataclass(dto)
    assert dto.texto == ""
    with pytest.raises(FrozenInstanceError):
        dto.texto = "mutado"

    headers = _register_pro_admin(client, "stt_short")
    resp = client.post(
        "/api/agente/transcribir-audio",
        headers=headers,
        files={"audio": ("voz.webm", b"x" * 99, "audio/webm")},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"texto": ""}


def test_transcription_without_credentials_returns_empty_string(client, monkeypatch):
    """Missing Groq and Gemini keys returns {'texto': ''}."""
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    headers = _register_pro_admin(client, "stt_nokeys")
    resp = client.post(
        "/api/agente/transcribir-audio",
        headers=headers,
        files={"audio": ("voz.webm", b"A" * 200, "audio/webm")},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"texto": ""}


def test_transcription_groq_success_and_no_audio_files_persisted(client, monkeypatch):
    """Groq Whisper succeeds first and never writes any audio/temp file to disk."""
    monkeypatch.setenv("GROQ_API_KEY", "fake-groq-key")
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    captured = {}

    class FakeTranscriptions:
        def create(self, *, file, model, language):
            captured["file"] = file
            captured["model"] = model
            captured["language"] = language
            return types.SimpleNamespace(text="  vendi dos arroz diana  ")

    class FakeGroq:
        def __init__(self, api_key):
            captured["api_key"] = api_key
            self.audio = types.SimpleNamespace(transcriptions=FakeTranscriptions())

    fake_groq_mod = types.ModuleType("groq")
    fake_groq_mod.Groq = FakeGroq
    monkeypatch.setitem(sys.modules, "groq", fake_groq_mod)

    tmp_dir = Path(tempfile.gettempdir())
    repo_audio_before = set(REPO_ROOT.glob("*.webm"))
    tmp_audio_before = set(tmp_dir.glob("*voz*.webm"))

    headers = _register_pro_admin(client, "stt_groq")
    payload_bytes = b"O" * 256
    resp = client.post(
        "/api/agente/transcribir-audio",
        headers=headers,
        files={"audio": ("voz.webm", payload_bytes, "audio/webm")},
    )

    assert resp.status_code == 200, resp.text
    assert resp.json() == {"texto": "vendi dos arroz diana"}
    assert captured["api_key"] == "fake-groq-key"
    assert captured["model"] == "whisper-large-v3"
    assert captured["language"] == "es"
    assert captured["file"] == ("voz.webm", payload_bytes)
    assert set(REPO_ROOT.glob("*.webm")) == repo_audio_before
    assert set(tmp_dir.glob("*voz*.webm")) == tmp_audio_before


def test_transcription_groq_failure_falls_back_to_gemini_success(client, monkeypatch):
    """When Groq fails, transcription falls back to Google Gemini and returns stripped text."""
    monkeypatch.setenv("GROQ_API_KEY", "fake-groq-key")
    monkeypatch.setenv("GOOGLE_API_KEY", "fake-google-key")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-test-model")

    class FailingTranscriptions:
        def create(self, **_kwargs):
            raise RuntimeError("groq timeout")

    class FailingGroq:
        def __init__(self, api_key):
            self.audio = types.SimpleNamespace(transcriptions=FailingTranscriptions())

    fake_groq_mod = types.ModuleType("groq")
    fake_groq_mod.Groq = FailingGroq
    monkeypatch.setitem(sys.modules, "groq", fake_groq_mod)

    gemini_captured = {}

    class FakeGenerativeModel:
        def __init__(self, model_name):
            gemini_captured["model_name"] = model_name

        def generate_content(self, parts):
            gemini_captured["parts"] = parts
            return types.SimpleNamespace(text="  cuanto arroz queda  ")

    fake_genai_mod = types.ModuleType("google.generativeai")
    fake_genai_mod.configure = lambda api_key: gemini_captured.setdefault("api_key", api_key)
    fake_genai_mod.GenerativeModel = FakeGenerativeModel

    fake_google_pkg = types.ModuleType("google")
    fake_google_pkg.generativeai = fake_genai_mod
    monkeypatch.setitem(sys.modules, "google", fake_google_pkg)
    monkeypatch.setitem(sys.modules, "google.generativeai", fake_genai_mod)

    headers = _register_pro_admin(client, "stt_fallback")
    payload_bytes = b"G" * 200
    resp = client.post(
        "/api/agente/transcribir-audio",
        headers=headers,
        files={"audio": ("clip.ogg", payload_bytes, "audio/ogg")},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"texto": "cuanto arroz queda"}
    assert gemini_captured["api_key"] == "fake-google-key"
    assert gemini_captured["model_name"] == "gemini-test-model"
    assert gemini_captured["parts"][1] == {"mime_type": "audio/ogg", "data": payload_bytes}


def test_transcription_both_providers_fail_returns_empty_string(client, monkeypatch):
    """When both Groq and Gemini fail, endpoint degrades gracefully to {'texto': ''}."""
    monkeypatch.setenv("GROQ_API_KEY", "fake-groq-key")
    monkeypatch.setenv("GEMINI_API_KEY", "fake-gemini-key")

    class FailingGroq:
        def __init__(self, api_key):
            raise RuntimeError("groq error")

    class FailingGeminiModel:
        def __init__(self, model_name):
            pass

        def generate_content(self, _parts):
            raise RuntimeError("gemini error")

    fake_groq_mod = types.ModuleType("groq")
    fake_groq_mod.Groq = FailingGroq
    monkeypatch.setitem(sys.modules, "groq", fake_groq_mod)

    fake_genai_mod = types.ModuleType("google.generativeai")
    fake_genai_mod.configure = lambda api_key: None
    fake_genai_mod.GenerativeModel = FailingGeminiModel
    fake_google_pkg = types.ModuleType("google")
    fake_google_pkg.generativeai = fake_genai_mod
    monkeypatch.setitem(sys.modules, "google", fake_google_pkg)
    monkeypatch.setitem(sys.modules, "google.generativeai", fake_genai_mod)

    headers = _register_pro_admin(client, "stt_both_fail")
    resp = client.post(
        "/api/agente/transcribir-audio",
        headers=headers,
        files={"audio": ("voz.webm", b"Z" * 200, "audio/webm")},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"texto": ""}
