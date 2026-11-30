"""Immutable DTO contracts exposed by auth_tenancy."""
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID


@dataclass(frozen=True)
class CompanySummaryDTO:
    """Public company snapshot exposed across module boundaries."""

    id: UUID
    nombre_comercial: str
    nit_o_cedula: str
    plan: str
    is_active: bool


@dataclass(frozen=True)
class CompanyDetailDTO:
    """Full immutable company record including trial and audit metadata."""

    id: UUID
    nombre_comercial: str
    nit_o_cedula: str
    plan: str
    trial_expires_at: datetime | None
    created_at: datetime
    is_active: bool


@dataclass(frozen=True)
class CompanyAdminDTO:
    """Immutable superadmin company overview including user count."""

    id: UUID
    nombre_comercial: str
    nit_o_cedula: str
    plan: str
    is_active: bool
    trial_expires_at: datetime | None
    total_usuarios: int


@dataclass(frozen=True)
class UserSummaryDTO:
    """Public user snapshot exposed across module boundaries."""

    id: UUID
    empresa_id: UUID
    email: str
    nombre: str | None
    rol: str
    is_active: bool


@dataclass(frozen=True)
class UserAccountDTO:
    """Full immutable user/employee record exposed by AuthTenancyFacade."""

    id: UUID
    empresa_id: UUID
    email: str
    nombre: str | None
    rol: str
    created_at: datetime
    is_active: bool


@dataclass(frozen=True)
class AuthTokenDTO:
    """Immutable JWT authentication payload returned by login and registration."""

    access_token: str
    token_type: str
    usuario: UserAccountDTO
