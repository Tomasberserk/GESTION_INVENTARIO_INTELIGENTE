"""Public facade for inventario bounded context."""
from decimal import Decimal
from uuid import UUID

from fastapi import UploadFile
from sqlalchemy.orm import Session

from app.inventario.api.contracts import (
    InventoryListDTO,
    ProductDTO,
    StockDeductionResultDTO,
)
from app.inventario.internal import service as _internal_service
from app.schemas.producto import ProductoActualizar, ProductoCrear


class InventarioFacade:
    """Public entry point for product catalog and inventory stock operations."""

    @staticmethod
    def validar_y_descontar_stock_atomic(
        empresa_id: UUID,
        producto_id: UUID,
        cantidad: Decimal,
        db: Session,
    ) -> StockDeductionResultDTO:
        """Lock product row (SELECT FOR UPDATE), validate stock, and deduct quantity."""
        return _internal_service.lock_and_deduct_stock(
            empresa_id=empresa_id,
            producto_id=producto_id,
            cantidad=cantidad,
            db=db,
        )

    @staticmethod
    def crear_producto(
        data: ProductoCrear,
        db: Session,
        commit: bool = True,
    ) -> ProductDTO:
        """Create an active product with a fresh UUID and return an immutable ProductDTO."""
        return _internal_service.create_product(data=data, db=db, commit=commit)

    @staticmethod
    def reabastecer_producto(
        producto_id: UUID,
        empresa_id: UUID,
        cantidad: float | Decimal,
        db: Session,
        commit: bool = True,
        nuevo_precio_costo: float | Decimal | None = None,
        nuevo_precio_venta: float | Decimal | None = None,
    ) -> ProductDTO:
        """Restock a product atomically under row lock and return an immutable ProductDTO."""
        return _internal_service.restock_product(
            producto_id=producto_id,
            empresa_id=empresa_id,
            cantidad=cantidad,
            db=db,
            commit=commit,
            nuevo_precio_costo=nuevo_precio_costo,
            nuevo_precio_venta=nuevo_precio_venta,
        )

    @staticmethod
    def obtener_producto(
        producto_id: UUID,
        empresa_id: UUID,
        db: Session,
    ) -> ProductDTO:
        """Return an immutable ProductDTO for an active product belonging to the tenant."""
        return _internal_service.get_product_by_id(
            producto_id=producto_id,
            empresa_id=empresa_id,
            db=db,
        )

    @staticmethod
    def listar_productos_empresa(
        empresa_id: UUID,
        db: Session,
    ) -> InventoryListDTO:
        """Return an immutable InventoryListDTO for an active company."""
        return _internal_service.list_company_products(empresa_id=empresa_id, db=db)

    @staticmethod
    def actualizar_producto(
        producto_id: UUID,
        empresa_id: UUID,
        data: ProductoActualizar,
        db: Session,
    ) -> ProductDTO:
        """Update an active product and return an immutable ProductDTO."""
        return _internal_service.update_product(
            producto_id=producto_id,
            empresa_id=empresa_id,
            data=data,
            db=db,
        )

    @staticmethod
    def eliminar_producto(
        producto_id: UUID,
        empresa_id: UUID,
        db: Session,
    ) -> None:
        """Soft-delete an active product (is_active=False)."""
        _internal_service.deactivate_product(
            producto_id=producto_id,
            empresa_id=empresa_id,
            db=db,
        )

    @staticmethod
    async def guardar_imagen_producto(
        producto_id: UUID,
        empresa_id: UUID,
        file: UploadFile,
        db: Session,
    ) -> str:
        """Validate and persist a product image, returning its public media URL."""
        return await _internal_service.save_product_image(
            producto_id=producto_id,
            empresa_id=empresa_id,
            file=file,
            db=db,
        )
