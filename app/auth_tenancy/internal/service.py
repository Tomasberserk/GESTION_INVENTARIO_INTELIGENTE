"""Internal domain queries and operations for auth_tenancy."""
import os
from datetime import datetime, timedelta, timezone
from uuid import UUID

import bcrypt
import jwt
from fastapi import HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app import models
from app.auth_tenancy.api.contracts import (
    AuthTokenDTO,
    CompanyAdminDTO,
    CompanyDetailDTO,
    CompanySummaryDTO,
    UserAccountDTO,
    UserSummaryDTO,
)
from app.core.logging import log_security_event
from app.schemas.empresa import EmpresaCrear
from app.schemas.usuario import EmpleadoCrear, UsuarioCrear, UsuarioCrearConEmpresa

ALGORITHM = "HS256"
DURACION_TRIAL_DIAS = 15
MAX_CAJEROS_BASIC = 3


def _get_secret_key() -> str:
    secret_key = os.getenv("SECRET_KEY", "")
    if not secret_key:
        raise ValueError("SECRET_KEY no está configurada en las variables de entorno")
    return secret_key


def _get_access_token_expire_minutes() -> int:
    return int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "30"))


def _hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def _verify_password(plain: str, hashed: str) -> bool:
    return bcrypt.checkpw(plain.encode("utf-8"), hashed.encode("utf-8"))


def _create_access_token(data: dict, expires_delta: timedelta | None = None) -> str:
    payload = data.copy()
    expire = datetime.now(timezone.utc) + (
        expires_delta or timedelta(minutes=_get_access_token_expire_minutes())
    )
    payload["exp"] = expire
    return jwt.encode(payload, _get_secret_key(), algorithm=ALGORITHM)


def _initialize_trial(empresa: models.Empresa) -> None:
    if empresa.trial_expires_at is None:
        empresa.trial_expires_at = datetime.now(timezone.utc) + timedelta(
            days=DURACION_TRIAL_DIAS
        )


def _to_company_summary(empresa: models.Empresa) -> CompanySummaryDTO:
    return CompanySummaryDTO(
        id=empresa.id,
        nombre_comercial=empresa.nombre_comercial,
        nit_o_cedula=empresa.nit_o_cedula,
        plan=empresa.plan.value if empresa.plan else "basic",
        is_active=empresa.is_active,
    )


def _to_company_detail(empresa: models.Empresa) -> CompanyDetailDTO:
    return CompanyDetailDTO(
        id=empresa.id,
        nombre_comercial=empresa.nombre_comercial,
        nit_o_cedula=empresa.nit_o_cedula,
        plan=empresa.plan.value if empresa.plan else "basic",
        trial_expires_at=empresa.trial_expires_at,
        created_at=empresa.created_at,
        is_active=empresa.is_active,
    )


def _to_user_account(usuario: models.Usuario) -> UserAccountDTO:
    return UserAccountDTO(
        id=usuario.id,
        empresa_id=usuario.empresa_id,
        email=usuario.email,
        nombre=usuario.nombre,
        rol=usuario.rol.value if usuario.rol else "tendero",
        created_at=usuario.created_at,
        is_active=usuario.is_active,
    )


def get_active_company_or_404(empresa_id: UUID, db: Session) -> CompanySummaryDTO:
    """Verify that a tenant company exists and is active, returning an immutable DTO."""
    empresa = (
        db.query(models.Empresa)
        .filter(
            models.Empresa.id == empresa_id,
            models.Empresa.is_active.is_(True),
        )
        .first()
    )
    if not empresa:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Empresa no encontrada",
        )
    return _to_company_summary(empresa)


def get_company_seller_or_404(usuario_id: UUID, empresa_id: UUID, db: Session) -> UserSummaryDTO:
    """Verify that a seller user belongs to the specified company."""
    vendedor = (
        db.query(models.Usuario)
        .filter(
            models.Usuario.id == usuario_id,
            models.Usuario.empresa_id == empresa_id,
        )
        .first()
    )
    if not vendedor:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Vendedor no encontrado en esta empresa",
        )
    return UserSummaryDTO(
        id=vendedor.id,
        empresa_id=vendedor.empresa_id,
        email=vendedor.email,
        nombre=vendedor.nombre,
        rol=vendedor.rol.value if vendedor.rol else "tendero",
        is_active=vendedor.is_active,
    )


def register_user_and_issue_token(
    data: UsuarioCrear,
    db: Session,
    ip: str = "unknown",
) -> AuthTokenDTO:
    """Register a user into an existing active company and issue a JWT token."""
    if db.query(models.Usuario).filter(models.Usuario.email == data.email).first():
        log_security_event(
            "REGISTRATION_FAILED_EMAIL_DUPLICATE", data.email, ip=ip, level="WARNING"
        )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Este email ya está registrado",
        )

    empresa = (
        db.query(models.Empresa)
        .filter(
            models.Empresa.id == data.empresa_id,
            models.Empresa.is_active.is_(True),
        )
        .first()
    )
    if not empresa:
        log_security_event(
            "REGISTRATION_FAILED_COMPANY_NOT_FOUND", data.email, ip=ip, level="WARNING"
        )
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Empresa no encontrada",
        )

    usuario = models.Usuario(
        nombre=data.nombre,
        email=data.email,
        hashed_password=_hash_password(data.password),
        empresa_id=data.empresa_id,
        rol=data.rol,
        is_active=True,
    )
    db.add(usuario)
    db.commit()
    db.refresh(usuario)

    token = _create_access_token({"sub": str(usuario.id)})
    log_security_event("REGISTRATION_SUCCESS", usuario.email, user_id=str(usuario.id), ip=ip)
    return AuthTokenDTO(
        access_token=token,
        token_type="bearer",  # nosec B106
        usuario=_to_user_account(usuario),
    )


def register_user_with_company(
    data: UsuarioCrearConEmpresa,
    db: Session,
    ip: str = "unknown",
) -> AuthTokenDTO:
    """Atomically register a new company (with 15-day trial) and its initial user."""
    if db.query(models.Usuario).filter(models.Usuario.email == data.email).first():
        log_security_event(
            "REGISTRATION_FAILED_EMAIL_DUPLICATE", data.email, ip=ip, level="WARNING"
        )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Este email ya está registrado",
        )

    if (
        db.query(models.Empresa)
        .filter(models.Empresa.nit_o_cedula == data.nit_o_cedula)
        .first()
    ):
        log_security_event(
            "REGISTRATION_FAILED_NIT_DUPLICATE", data.email, ip=ip, level="WARNING"
        )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Ya existe una empresa con NIT/Cédula '{data.nit_o_cedula}'",
        )

    try:
        empresa = models.Empresa(
            nombre_comercial=data.nombre_comercial.strip(),
            nit_o_cedula=data.nit_o_cedula.strip(),
            is_active=True,
        )
        _initialize_trial(empresa)
        db.add(empresa)
        db.flush()

        usuario = models.Usuario(
            nombre=data.nombre,
            email=data.email,
            hashed_password=_hash_password(data.password),
            empresa_id=empresa.id,
            rol=data.rol,
            is_active=True,
        )
        db.add(usuario)
        db.commit()
        db.refresh(usuario)

        token = _create_access_token({"sub": str(usuario.id)})
        log_security_event(
            "REGISTRATION_WITH_COMPANY_SUCCESS",
            data.email,
            user_id=str(usuario.id),
            ip=ip,
        )
        return AuthTokenDTO(
            access_token=token,
            token_type="bearer",  # nosec B106
            usuario=_to_user_account(usuario),
        )
    except HTTPException:
        db.rollback()
        raise
    except Exception as exc:
        db.rollback()
        log_security_event("REGISTRATION_WITH_COMPANY_ERROR", data.email, ip=ip, level="ERROR")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Error interno durante el registro de la empresa y usuario",
        ) from exc


def authenticate_user(
    email: str,
    password: str,
    db: Session,
    ip: str = "unknown",
) -> AuthTokenDTO:
    """Authenticate user credentials and return an immutable JWT payload."""
    invalid_credentials = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Credenciales inválidas",
        headers={"WWW-Authenticate": "Bearer"},
    )

    usuario = db.query(models.Usuario).filter(models.Usuario.email == email).first()
    if not usuario or not _verify_password(password, usuario.hashed_password):
        log_security_event("LOGIN_FAILED", email, ip=ip, level="WARNING")
        raise invalid_credentials

    if not usuario.is_active:
        log_security_event(
            "LOGIN_BLOCKED_INACTIVE_USER", email, user_id=str(usuario.id), ip=ip, level="WARNING"
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Usuario desactivado. Contacta al administrador.",
        )

    token = _create_access_token({"sub": str(usuario.id)})
    log_security_event("LOGIN_SUCCESS", usuario.email, user_id=str(usuario.id), ip=ip)
    return AuthTokenDTO(
        access_token=token,
        token_type="bearer",  # nosec B106
        usuario=_to_user_account(usuario),
    )


def get_user_profile_or_404(
    usuario_id: UUID,
    empresa_id: UUID,
    db: Session,
) -> UserAccountDTO:
    """Return immutable user profile for an authenticated tenant user."""
    usuario = (
        db.query(models.Usuario)
        .filter(
            models.Usuario.id == usuario_id,
            models.Usuario.empresa_id == empresa_id,
            models.Usuario.is_active.is_(True),
        )
        .first()
    )
    if not usuario:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Usuario no encontrado",
        )
    return _to_user_account(usuario)


def create_company(data: EmpresaCrear, db: Session) -> CompanyDetailDTO:
    """Create a new tenant company on BASIC plan with 15-day trial initialized."""
    if (
        db.query(models.Empresa)
        .filter(models.Empresa.nit_o_cedula == data.nit_o_cedula)
        .first()
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Ya existe una empresa con NIT/Cédula '{data.nit_o_cedula}'",
        )

    empresa = models.Empresa(
        nombre_comercial=data.nombre_comercial,
        nit_o_cedula=data.nit_o_cedula,
        plan=models.PlanEmpresa.BASIC,
    )
    _initialize_trial(empresa)
    db.add(empresa)
    db.commit()
    db.refresh(empresa)
    return _to_company_detail(empresa)


def get_company_detail_or_404(empresa_id: UUID, db: Session) -> CompanyDetailDTO:
    """Return full immutable details for an active company or raise uniform 404."""
    empresa = (
        db.query(models.Empresa)
        .filter(
            models.Empresa.id == empresa_id,
            models.Empresa.is_active.is_(True),
        )
        .first()
    )
    if not empresa:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Empresa no encontrada",
        )
    return _to_company_detail(empresa)


def get_company_detail_for_user(
    empresa_id: UUID,
    current_empresa_id: UUID,
    db: Session,
) -> CompanyDetailDTO:
    """Enforce tenant ownership and return active company detail DTO."""
    if current_empresa_id != empresa_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Acceso no autorizado",
        )
    return get_company_detail_or_404(empresa_id=empresa_id, db=db)


def list_cashiers(empresa_id: UUID, db: Session) -> list[UserAccountDTO]:
    """List all TENDERO cashiers belonging to the tenant ordered by creation time."""
    cajeros = (
        db.query(models.Usuario)
        .filter(
            models.Usuario.empresa_id == empresa_id,
            models.Usuario.rol == models.RolUsuario.TENDERO,
        )
        .order_by(models.Usuario.created_at.asc())
        .all()
    )
    return [_to_user_account(cajero) for cajero in cajeros]


def create_cashier(
    empresa_id: UUID,
    data: EmpleadoCrear,
    db: Session,
) -> UserAccountDTO:
    """Create a cashier using SELECT FOR UPDATE on company row to enforce BASIC plan cap."""
    if db.query(models.Usuario).filter(models.Usuario.email == data.email).first():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El correo electrónico ya está registrado",
        )

    empresa = (
        db.query(models.Empresa)
        .filter(models.Empresa.id == empresa_id)
        .with_for_update()
        .first()
    )
    if not empresa:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Empresa no encontrada",
        )

    if empresa.plan == models.PlanEmpresa.BASIC:
        cajeros_activos = (
            db.query(models.Usuario)
            .filter(
                models.Usuario.empresa_id == empresa_id,
                models.Usuario.rol == models.RolUsuario.TENDERO,
                models.Usuario.is_active.is_(True),
            )
            .count()
        )
        if cajeros_activos >= MAX_CAJEROS_BASIC:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    "Has alcanzado el límite de 3 cajeros activos en tu Plan Básico. "
                    "Actualiza al Plan Pro para cajeros ilimitados."
                ),
            )

    nuevo_cajero = models.Usuario(
        email=data.email,
        nombre=data.nombre,
        hashed_password=_hash_password(data.password),
        empresa_id=empresa_id,
        rol=models.RolUsuario.TENDERO,
        is_active=True,
    )
    db.add(nuevo_cajero)
    db.commit()
    db.refresh(nuevo_cajero)
    return _to_user_account(nuevo_cajero)


def toggle_cashier_status(
    empresa_id: UUID,
    cajero_id: UUID,
    nuevo_estado: bool,
    db: Session,
) -> UserAccountDTO:
    """Activate or deactivate a cashier, enforcing BASIC plan active cap under row lock."""
    cajero = (
        db.query(models.Usuario)
        .filter(
            models.Usuario.id == cajero_id,
            models.Usuario.empresa_id == empresa_id,
            models.Usuario.rol == models.RolUsuario.TENDERO,
        )
        .first()
    )
    if not cajero:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Cajero no encontrado",
        )

    if cajero.is_active == nuevo_estado:
        return _to_user_account(cajero)

    if nuevo_estado is True:
        empresa = (
            db.query(models.Empresa)
            .filter(models.Empresa.id == empresa_id)
            .with_for_update()
            .first()
        )
        if empresa and empresa.plan == models.PlanEmpresa.BASIC:
            cajeros_activos = (
                db.query(models.Usuario)
                .filter(
                    models.Usuario.empresa_id == empresa_id,
                    models.Usuario.rol == models.RolUsuario.TENDERO,
                    models.Usuario.is_active.is_(True),
                )
                .count()
            )
            if cajeros_activos >= MAX_CAJEROS_BASIC:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=(
                        "Has alcanzado el límite de 3 cajeros activos en tu Plan Básico. "
                        "Actualiza al Plan Pro para cajeros ilimitados."
                    ),
                )

    cajero.is_active = nuevo_estado
    db.commit()
    db.refresh(cajero)
    return _to_user_account(cajero)


def _get_company_admin_or_404(empresa_id: UUID, db: Session) -> models.Empresa:
    """Fetch any company (active or inactive) for superadmin administration."""
    empresa = db.query(models.Empresa).filter(models.Empresa.id == empresa_id).first()
    if not empresa:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Empresa no encontrada",
        )
    return empresa


def list_companies_admin(db: Session) -> list[CompanyAdminDTO]:
    """List all companies (including inactive) with aggregated user counts."""
    counts = dict(
        db.query(models.Usuario.empresa_id, func.count(models.Usuario.id))
        .group_by(models.Usuario.empresa_id)
        .all()
    )
    empresas = db.query(models.Empresa).order_by(models.Empresa.created_at.desc()).all()
    return [
        CompanyAdminDTO(
            id=empresa.id,
            nombre_comercial=empresa.nombre_comercial,
            nit_o_cedula=empresa.nit_o_cedula,
            plan=empresa.plan.value if empresa.plan else "basic",
            is_active=empresa.is_active,
            trial_expires_at=empresa.trial_expires_at,
            total_usuarios=counts.get(empresa.id, 0),
        )
        for empresa in empresas
    ]


def update_company_trial_admin(
    empresa_id: UUID,
    trial_expires_at: datetime | None,
    db: Session,
) -> CompanyDetailDTO:
    """Update trial expiration date for any company without active-only filtering."""
    empresa = _get_company_admin_or_404(empresa_id=empresa_id, db=db)
    empresa.trial_expires_at = trial_expires_at
    db.commit()
    db.refresh(empresa)
    return _to_company_detail(empresa)


def update_company_status_admin(
    empresa_id: UUID,
    is_active: bool,
    db: Session,
) -> CompanyDetailDTO:
    """Update active flag for any company without active-only filtering."""
    empresa = _get_company_admin_or_404(empresa_id=empresa_id, db=db)
    empresa.is_active = is_active
    db.commit()
    db.refresh(empresa)
    return _to_company_detail(empresa)


def update_company_plan_admin(
    empresa_id: UUID,
    plan: str,
    db: Session,
) -> CompanyDetailDTO:
    """Validate plan enum first and update the subscription plan atomically."""
    try:
        nuevo_plan = models.PlanEmpresa(plan)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Plan inválido. Valores permitidos: {[p.value for p in models.PlanEmpresa]}",
        ) from exc

    empresa = _get_company_admin_or_404(empresa_id=empresa_id, db=db)
    empresa.plan = nuevo_plan
    db.commit()
    db.refresh(empresa)
    return _to_company_detail(empresa)


def deactivate_company_admin(empresa_id: UUID, db: Session) -> None:
    """Logically deactivate a company by setting is_active=False."""
    empresa = _get_company_admin_or_404(empresa_id=empresa_id, db=db)
    empresa.is_active = False
    db.commit()
