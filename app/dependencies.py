import time
import uuid

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app import models
from app.auth_tenancy.api.facade import AuthTenancyFacade
from app.database import get_db
from app.models import RolUsuario
from app.platform.auth_diagnostics import auth_db_stage, observe_auth_database
from app.platform.metrics import (
    HTTP_REQUEST_STARTED_AT,
    record_checkout_auth_duration,
    record_checkout_pre_auth_duration,
)
from app.services.auth_service import ALGORITHM, SECRET_KEY

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/token")

CHECKOUT_POST_ROUTE = "/api/v1/ventas/{empresa_id}"


def is_checkout_post_route(
    method: str, route_template: str | None, request_path: str | None = None
) -> bool:
    """Return whether a routed request is the canonical POS checkout endpoint."""
    if method != "POST":
        return False
    if route_template == CHECKOUT_POST_ROUTE:
        return True
    # Included routers can expose the original template without their prefix.
    # Inspect the path only to select the canonical route; never label it.
    prefix = "/api/v1/ventas/"
    return (
        route_template == "/ventas/{empresa_id}"
        and request_path is not None
        and request_path.startswith(prefix)
        and bool(request_path[len(prefix):])
        and "/" not in request_path[len(prefix):]
    )


def get_current_user(
    request: Request,
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> models.Usuario:
    route = request.scope.get("route")
    route_template = getattr(route, "path", None)
    request_path = request.scope.get("path", "")
    root_path = request.scope.get("root_path", "").rstrip("/")
    if root_path and request_path.startswith(root_path + "/"):
        request_path = request_path[len(root_path):]
    record_checkout_auth = is_checkout_post_route(
        request.method, route_template, request_path
    )
    started = time.perf_counter() if record_checkout_auth else None
    arrived = request.scope.get(HTTP_REQUEST_STARTED_AT)
    if started is not None and isinstance(arrived, (int, float)) and arrived <= started:
        record_checkout_pre_auth_duration(started - arrived)
    _no_autenticado = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="No autenticado o token inválido",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        try:
            payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
            user_id: str | None = payload.get("sub")
            if user_id is None:
                raise _no_autenticado
            user_id_uuid = uuid.UUID(user_id)
        except (jwt.InvalidTokenError, ValueError, TypeError) as exc:
            raise _no_autenticado from exc

        with observe_auth_database(db, enabled=record_checkout_auth):
            with auth_db_stage("user_lookup"):
                usuario = db.query(models.Usuario).filter(
                    models.Usuario.id == user_id_uuid,
                ).first()

            if not usuario:
                raise _no_autenticado

            if not usuario.is_active:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Usuario desactivado. Contacta al administrador.",
                )

            with auth_db_stage("company_check"):
                AuthTenancyFacade.ensure_active_company(empresa_id=usuario.empresa_id, db=db)
            return usuario
    finally:
        if started is not None:
            record_checkout_auth_duration(time.perf_counter() - started)


def require_pro_entitlement(
    current_user: models.Usuario = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> models.Usuario:
    """Verifica que la empresa del usuario autenticado tenga derecho de uso Pro (o trial de 15 días activo).
    
    Aplica principio Fail-Closed y aislamiento estricto por empresa.
    """
    AuthTenancyFacade.ensure_active_company(empresa_id=current_user.empresa_id, db=db)

    empresa = db.query(models.Empresa).filter(
        models.Empresa.id == current_user.empresa_id,
        models.Empresa.is_active.is_(True),
    ).first()

    from app.services import entitlement_service
    tiene_acceso, estado, meta = entitlement_service.verificar_acceso_pro(empresa)
    if not tiene_acceso:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "code": "PRO_REQUIRED",
                "message": "Esta función requiere el Plan Pro o una prueba activa de 15 días.",
                "estado_suscripcion": estado,
                "dias_trial_restantes": meta.get("dias_trial_restantes", 0),
            },
        )
    return current_user


def get_current_user_admin(
    current_user: models.Usuario = Depends(get_current_user),
) -> models.Usuario:
    if current_user.rol != RolUsuario.ADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Se requieren permisos de administrador",
        )
    return current_user
