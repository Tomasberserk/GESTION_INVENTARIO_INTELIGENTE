"""Public API for inventario module."""
from app.inventario.api.contracts import (
    InventoryListDTO,
    ProductDTO,
    StockDeductionResultDTO,
)
from app.inventario.api.facade import InventarioFacade

__all__ = [
    "InventarioFacade",
    "InventoryListDTO",
    "ProductDTO",
    "StockDeductionResultDTO",
]
