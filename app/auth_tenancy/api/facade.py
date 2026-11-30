"""Public facade for auth_tenancy bounded context."""
from datetime import datetime
from uuid import UUID

from sqlalchemy.orm import Session

from app.auth_tenancy.api.contracts import (
    AuthTokenDTO,
    CompanyAdminDTO,
    CompanyDetailDTO,
    CompanySummaryDTO,
    UserAccountDTO,
    UserSummaryDTO,
)
from app.auth_tenancy.internal import service as _internal_service
from app.schemas.empresa import EmpresaCrear
from app.schemas.usuario import EmpleadoCrear, UsuarioCrear, UsuarioCrearConEmpresa


class AuthTenancyFacade:
    """Entry point for identity, authentication, tenant company, and cashier operations."""

    @staticmethod
    def ensure_active_company(empresa_id: UUID, db: Session) -> CompanySummaryDTO:
        """Validate and return active company summary DTO or raise 404."""
        return _internal_service.get_active_company_or_404(empresa_id=empresa_id, db=db)

    @staticmethod
    def ensure_company_seller(usuario_id: UUID, empresa_id: UUID, db: Session) -> UserSummaryDTO:
        """Validate that a seller belongs to the given tenant company or raise 404."""
        return _internal_service.get_company_seller_or_404(
            usuario_id=usuario_id,
            empresa_id=empresa_id,
            db=db,
        )

    @staticmethod
    def registrar_usuario(
        data: UsuarioCrear,
        db: Session,
        ip: str = "unknown",
    ) -> AuthTokenDTO:
        """Register a user into an existing active company and issue a JWT token."""
        return _internal_service.register_user_and_issue_token(data=data, db=db, ip=ip)

    @staticmethod
    def registrar_usuario_con_empresa(
        data: UsuarioCrearConEmpresa,
        db: Session,
        ip: str = "unknown",
    ) -> AuthTokenDTO:
        """Atomically register a new company (with 15-day trial) and user."""
        return _internal_service.register_user_with_company(data=data, db=db, ip=ip)

    @staticmethod
    def login_usuario(
        email: str,
        password: str,
        db: Session,
        ip: str = "unknown",
    ) -> AuthTokenDTO:
        """Authenticate credentials and return an immutable AuthTokenDTO."""
        return _internal_service.authenticate_user(
            email=email,
            password=password,
            db=db,
            ip=ip,
        )

    @staticmethod
    def obtener_perfil_usuario(
        usuario_id: UUID,
        empresa_id: UUID,
        db: Session,
    ) -> UserAccountDTO:
        """Return immutable UserAccountDTO for an authenticated active user."""
        return _internal_service.get_user_profile_or_404(
            usuario_id=usuario_id,
            empresa_id=empresa_id,
            db=db,
        )

    @staticmethod
    def crear_empresa(data: EmpresaCrear, db: Session) -> CompanyDetailDTO:
        """Create a new company on BASIC plan with 15-day trial."""
        return _internal_service.create_company(data=data, db=db)

    @staticmethod
    def obtener_empresa(empresa_id: UUID, db: Session) -> CompanyDetailDTO:
        """Return immutable CompanyDetailDTO for an active company or raise 404."""
        return _internal_service.get_company_detail_or_404(empresa_id=empresa_id, db=db)

    @staticmethod
    def obtener_empresa_para_usuario(
        empresa_id: UUID,
        current_empresa_id: UUID,
        db: Session,
    ) -> CompanyDetailDTO:
        """Verify tenant ownership and return active CompanyDetailDTO."""
        return _internal_service.get_company_detail_for_user(
            empresa_id=empresa_id,
            current_empresa_id=current_empresa_id,
            db=db,
        )

    @staticmethod
    def listar_cajeros(empresa_id: UUID, db: Session) -> list[UserAccountDTO]:
        """List all cashiers for the given company as immutable UserAccountDTO objects."""
        return _internal_service.list_cashiers(empresa_id=empresa_id, db=db)

    @staticmethod
    def crear_cajero(
        empresa_id: UUID,
        data: EmpleadoCrear,
        db: Session,
    ) -> UserAccountDTO:
        """Create a cashier enforcing the BASIC plan 3-active-cashier limit."""
        return _internal_service.create_cashier(empresa_id=empresa_id, data=data, db=db)

    @staticmethod
    def cambiar_estado_cajero(
        empresa_id: UUID,
        cajero_id: UUID,
        nuevo_estado: bool,
        db: Session,
    ) -> UserAccountDTO:
        """Activate or deactivate a cashier enforcing BASIC plan concurrency rules."""
        return _internal_service.toggle_cashier_status(
            empresa_id=empresa_id,
            cajero_id=cajero_id,
            nuevo_estado=nuevo_estado,
            db=db,
        )

    @staticmethod
    def listar_empresas_admin(db: Session) -> list[CompanyAdminDTO]:
        """List all companies (active and inactive) with aggregated user counts."""
        return _internal_service.list_companies_admin(db=db)

    @staticmethod
    def actualizar_trial_admin(
        empresa_id: UUID,
        trial_expires_at: datetime | None,
        db: Session,
    ) -> CompanyDetailDTO:
        """Update trial expiration date for any company (active or inactive)."""
        return _internal_service.update_company_trial_admin(
            empresa_id=empresa_id,
            trial_expires_at=trial_expires_at,
            db=db,
        )

    @staticmethod
    def actualizar_estado_admin(
        empresa_id: UUID,
        is_active: bool,
        db: Session,
    ) -> CompanyDetailDTO:
        """Update active status for any company (active or inactive)."""
        return _internal_service.update_company_status_admin(
            empresa_id=empresa_id,
            is_active=is_active,
            db=db,
        )

    @staticmethod
    def actualizar_plan_admin(
        empresa_id: UUID,
        plan: str,
        db: Session,
    ) -> CompanyDetailDTO:
        """Validate and update subscription plan for any company."""
        return _internal_service.update_company_plan_admin(
            empresa_id=empresa_id,
            plan=plan,
            db=db,
        )

    @staticmethod
    def desactivar_empresa_admin(empresa_id: UUID, db: Session) -> None:
        """Soft-delete a company by setting is_active=False."""
        _internal_service.deactivate_company_admin(empresa_id=empresa_id, db=db)
