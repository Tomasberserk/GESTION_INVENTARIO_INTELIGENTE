"""Internal domain operations for product catalog, locking, and stock management."""
import os
import uuid as uuid_lib
from decimal import Decimal
from uuid import UUID

from fastapi import HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from app import models
from app.auth_tenancy.api.facade import AuthTenancyFacade
from app.inventario.api.contracts import (
    InventoryListDTO,
    ProductDTO,
    StockDeductionResultDTO,
)
from app.schemas.producto import ProductoActualizar, ProductoCrear

_EXTENSIONES_PERMITIDAS = {"jpg", "jpeg", "png", "webp"}


def _to_product_dto(producto: models.Producto) -> ProductDTO:
    unidad_valor = (
        producto.unidad_medida.value
        if hasattr(producto.unidad_medida, "value")
        else str(producto.unidad_medida)
    )
    categoria_valor = (
        producto.categoria.value
        if producto.categoria is not None and hasattr(producto.categoria, "value")
        else producto.categoria
    )
    return ProductDTO(
        id=producto.id,
        empresa_id=producto.empresa_id,
        nombre=producto.nombre,
        codigo_barras=producto.codigo_barras,
        precio_costo=float(producto.precio_costo),
        precio_venta=float(producto.precio_venta),
        cantidad_actual=float(producto.cantidad_actual),
        unidad_medida=unidad_valor,
        fecha_vencimiento=producto.fecha_vencimiento,
        categoria=categoria_valor,
        foto_url=producto.foto_url,
        created_at=producto.created_at,
        is_active=producto.is_active,
    )


def _get_active_product_or_404(
    producto_id: UUID,
    empresa_id: UUID,
    db: Session,
) -> models.Producto:
    producto = (
        db.query(models.Producto)
        .filter(
            models.Producto.id == producto_id,
            models.Producto.empresa_id == empresa_id,
            models.Producto.is_active.is_(True),
        )
        .first()
    )
    if not producto:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Producto no encontrado",
        )
    return producto


def _validate_unique_active_barcode(
    codigo_barras: str,
    empresa_id: UUID,
    db: Session,
    excluir_id: UUID | None = None,
) -> None:
    query = db.query(models.Producto).filter(
        models.Producto.codigo_barras == codigo_barras,
        models.Producto.empresa_id == empresa_id,
        models.Producto.is_active.is_(True),
    )
    if excluir_id:
        query = query.filter(models.Producto.id != excluir_id)
    if query.first():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Ya existe un producto con el código '{codigo_barras}'",
        )


def lock_and_deduct_stock(
    empresa_id: UUID,
    producto_id: UUID,
    cantidad: Decimal,
    db: Session,
) -> StockDeductionResultDTO:
    """Acquire row lock on product, verify available stock, and deduct quantity atomically."""
    producto = (
        db.query(models.Producto)
        .filter(
            models.Producto.id == producto_id,
            models.Producto.empresa_id == empresa_id,
            models.Producto.is_active.is_(True),
        )
        .with_for_update()
        .first()
    )

    if not producto:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Producto '{producto_id}' no encontrado "
                "o no pertenece a esta empresa"
            ),
        )

    if producto.cantidad_actual < cantidad:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                f"Stock insuficiente para '{producto.nombre}'. "
                f"Disponible: {producto.cantidad_actual}, "
                f"Solicitado: {cantidad}"
            ),
        )

    producto.cantidad_actual -= cantidad
    subtotal = producto.precio_venta * cantidad
    unidad_valor = (
        producto.unidad_medida.value
        if hasattr(producto.unidad_medida, "value")
        else str(producto.unidad_medida)
    )

    return StockDeductionResultDTO(
        producto_id=producto.id,
        nombre=producto.nombre,
        precio_unitario=producto.precio_venta,
        cantidad_descontada=cantidad,
        subtotal=subtotal,
        stock_restante=producto.cantidad_actual,
        codigo_barras=producto.codigo_barras,
        unidad_medida=unidad_valor,
    )


def create_product(
    data: ProductoCrear,
    db: Session,
    commit: bool = True,
) -> ProductDTO:
    """Create a new active product with a fresh UUID (never reactivating inactive rows)."""
    AuthTenancyFacade.ensure_active_company(empresa_id=data.empresa_id, db=db)
    _validate_unique_active_barcode(data.codigo_barras, data.empresa_id, db)

    producto = models.Producto(
        empresa_id=data.empresa_id,
        nombre=data.nombre,
        codigo_barras=data.codigo_barras,
        precio_costo=data.precio_costo,
        precio_venta=data.precio_venta,
        cantidad_actual=data.cantidad_actual,
        unidad_medida=data.unidad_medida,
        fecha_vencimiento=data.fecha_vencimiento,
        categoria=data.categoria,
        is_active=True,
    )
    db.add(producto)
    if commit:
        db.commit()
        db.refresh(producto)
    else:
        db.flush()
    return _to_product_dto(producto)


def restock_product(
    producto_id: UUID,
    empresa_id: UUID,
    cantidad: float | Decimal,
    db: Session,
    commit: bool = True,
    nuevo_precio_costo: float | Decimal | None = None,
    nuevo_precio_venta: float | Decimal | None = None,
) -> ProductDTO:
    """Increment stock under pessimistic row lock and optionally update cost/sale prices."""
    AuthTenancyFacade.ensure_active_company(empresa_id=empresa_id, db=db)
    producto = (
        db.query(models.Producto)
        .filter(
            models.Producto.id == producto_id,
            models.Producto.empresa_id == empresa_id,
            models.Producto.is_active.is_(True),
        )
        .with_for_update()
        .first()
    )
    if not producto:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Producto no encontrado en esta empresa",
        )

    producto.cantidad_actual += Decimal(str(cantidad))
    if nuevo_precio_costo is not None:
        producto.precio_costo = Decimal(str(nuevo_precio_costo))
    if nuevo_precio_venta is not None:
        producto.precio_venta = Decimal(str(nuevo_precio_venta))

    if commit:
        db.commit()
        db.refresh(producto)
    else:
        db.flush()
    return _to_product_dto(producto)


def get_product_by_id(
    producto_id: UUID,
    empresa_id: UUID,
    db: Session,
) -> ProductDTO:
    """Return an active product belonging to the tenant company."""
    producto = _get_active_product_or_404(producto_id, empresa_id, db)
    return _to_product_dto(producto)


def list_company_products(empresa_id: UUID, db: Session) -> InventoryListDTO:
    """Return all active catalog products for an active tenant company."""
    empresa = AuthTenancyFacade.ensure_active_company(empresa_id=empresa_id, db=db)
    productos = (
        db.query(models.Producto)
        .filter(
            models.Producto.empresa_id == empresa_id,
            models.Producto.is_active.is_(True),
        )
        .all()
    )
    dtos = tuple(_to_product_dto(p) for p in productos)
    return InventoryListDTO(
        tienda=empresa.nombre_comercial,
        total_items=len(dtos),
        inventario=dtos,
    )


def update_product(
    producto_id: UUID,
    empresa_id: UUID,
    data: ProductoActualizar,
    db: Session,
) -> ProductDTO:
    """Apply partial updates to an active product within the tenant company."""
    AuthTenancyFacade.ensure_active_company(empresa_id=empresa_id, db=db)
    producto = _get_active_product_or_404(producto_id, empresa_id, db)

    if data.codigo_barras and data.codigo_barras != producto.codigo_barras:
        _validate_unique_active_barcode(
            data.codigo_barras, empresa_id, db, excluir_id=producto_id
        )

    for campo, valor in data.model_dump(exclude_unset=True).items():
        setattr(producto, campo, valor)

    db.commit()
    db.refresh(producto)
    return _to_product_dto(producto)


def deactivate_product(
    producto_id: UUID,
    empresa_id: UUID,
    db: Session,
) -> None:
    """Soft-delete product (is_active=False) without physical deletion."""
    AuthTenancyFacade.ensure_active_company(empresa_id=empresa_id, db=db)
    producto = _get_active_product_or_404(producto_id, empresa_id, db)
    producto.is_active = False
    db.commit()


async def save_product_image(
    producto_id: UUID,
    empresa_id: UUID,
    file: UploadFile,
    db: Session,
) -> str:
    """Validate and store a product image (extension, max 5MB, magic bytes)."""
    AuthTenancyFacade.ensure_active_company(empresa_id=empresa_id, db=db)
    producto = _get_active_product_or_404(producto_id, empresa_id, db)

    extension = (
        file.filename.rsplit(".", 1)[-1].lower()
        if file.filename and "." in file.filename
        else ""
    )
    if extension not in _EXTENSIONES_PERMITIDAS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Extensión no permitida. Usa: {', '.join(_EXTENSIONES_PERMITIDAS)}",
        )

    content = await file.read()
    if len(content) > 5 * 1024 * 1024:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El archivo excede el tamaño máximo permitido de 5 MB",
        )

    es_imagen_valida = (
        content.startswith(b"\xff\xd8\xff")
        or content.startswith(b"\x89PNG\r\n\x1a\n")
        or (content.startswith(b"RIFF") and b"WEBP" in content[8:12])
    )
    if not es_imagen_valida:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "El contenido del archivo no es una imagen válida "
                "(debe ser un JPEG, PNG o WEBP real)"
            ),
        )

    upload_dir = os.getenv("UPLOAD_DIR", "media")
    os.makedirs(upload_dir, exist_ok=True)
    filename = f"{uuid_lib.uuid4()}.{extension}"
    filepath = os.path.join(upload_dir, filename)

    with open(filepath, "wb") as f:
        f.write(content)

    producto.foto_url = f"/media/{filename}"
    db.commit()
    return producto.foto_url
