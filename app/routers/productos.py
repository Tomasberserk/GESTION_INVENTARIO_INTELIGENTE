"""Product catalog HTTP routes routed exclusively through InventarioFacade."""
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, File, Query, UploadFile, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import get_current_user, get_current_user_admin
from app.inventario.api import InventarioFacade
from app.schemas.producto import (
    InventarioAdminRespuesta,
    InventarioCajeroRespuesta,
    ProductoActualizar,
    ProductoAdminOut,
    ProductoCajeroOut,
    ProductoCrear,
    ProductoRespuesta,
)

router = APIRouter(prefix="/productos", tags=["Productos"])


def _is_admin(current_user: Any) -> bool:
    role_val = getattr(current_user.rol, "value", current_user.rol)
    return str(role_val) == "admin"


@router.post("", response_model=ProductoAdminOut, status_code=status.HTTP_201_CREATED)
def crear_producto(
    data: ProductoCrear,
    db: Session = Depends(get_db),
    current_user: Any = Depends(get_current_user_admin),
):
    # empresa_id always comes from verified JWT to prevent multi-tenant spoofing
    return InventarioFacade.crear_producto(
        data=data.model_copy(update={"empresa_id": current_user.empresa_id}),
        db=db,
    )


@router.get("", response_model=InventarioAdminRespuesta | InventarioCajeroRespuesta)
def listar_productos(
    page: int = Query(1, ge=1, description="Page number (1-indexed)"),
    limit: int = Query(100, ge=1, le=100, description="Items per page (max 100)"),
    db: Session = Depends(get_db),
    current_user: Any = Depends(get_current_user),
):
    res = InventarioFacade.listar_productos_empresa(
        empresa_id=current_user.empresa_id,
        db=db,
    )
    offset = (page - 1) * limit
    items = res.inventario[offset : offset + limit]
    if _is_admin(current_user):
        return InventarioAdminRespuesta(
            tienda=res.tienda,
            total_items=res.total_items,
            inventario=[ProductoAdminOut.model_validate(p) for p in items],
        )
    return InventarioCajeroRespuesta(
        tienda=res.tienda,
        total_items=res.total_items,
        inventario=[ProductoCajeroOut.model_validate(p) for p in items],
    )


@router.get("/{producto_id}", response_model=ProductoAdminOut | ProductoCajeroOut)
def obtener_producto(
    producto_id: UUID,
    db: Session = Depends(get_db),
    current_user: Any = Depends(get_current_user),
):
    producto = InventarioFacade.obtener_producto(
        producto_id=producto_id,
        empresa_id=current_user.empresa_id,
        db=db,
    )
    if _is_admin(current_user):
        return ProductoAdminOut.model_validate(producto)
    return ProductoCajeroOut.model_validate(producto)


@router.put("/{producto_id}", response_model=ProductoRespuesta)
def actualizar_producto(
    producto_id: UUID,
    data: ProductoActualizar,
    db: Session = Depends(get_db),
    current_user: Any = Depends(get_current_user_admin),
):
    return InventarioFacade.actualizar_producto(
        producto_id=producto_id,
        empresa_id=current_user.empresa_id,
        data=data,
        db=db,
    )


@router.delete("/{producto_id}", status_code=status.HTTP_200_OK)
def eliminar_producto(
    producto_id: UUID,
    db: Session = Depends(get_db),
    current_user: Any = Depends(get_current_user_admin),
):
    InventarioFacade.eliminar_producto(
        producto_id=producto_id,
        empresa_id=current_user.empresa_id,
        db=db,
    )
    return {"mensaje": "Producto eliminado exitosamente"}


@router.post("/{producto_id}/imagen")
async def subir_imagen(
    producto_id: UUID,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: Any = Depends(get_current_user_admin),
):
    url = await InventarioFacade.guardar_imagen_producto(
        producto_id=producto_id,
        empresa_id=current_user.empresa_id,
        file=file,
        db=db,
    )
    return {"mensaje": "Imagen subida exitosamente", "url_acceso": url}
