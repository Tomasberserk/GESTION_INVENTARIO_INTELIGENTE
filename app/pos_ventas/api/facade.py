"""Public facade for pos_ventas bounded context."""
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from app.pos_ventas.api.contracts import SaleRecordDTO, SaleSummaryDTO
from app.pos_ventas.internal import service as _internal_service
from app.schemas.venta import VentaCrear


class VentasFacade:
    """Public entry point for POS checkout and historical sales operations."""

    @staticmethod
    def registrar_venta_atomica(
        empresa_id: UUID,
        data: VentaCrear,
        current_user: Any,
        db: Session,
        commit: bool = True,
    ) -> SaleSummaryDTO:
        """Execute an atomic POS checkout transaction."""
        return _internal_service.execute_checkout(
            empresa_id=empresa_id,
            data=data,
            current_user=current_user,
            db=db,
            commit=commit,
        )

    @staticmethod
    def listar_ventas_empresa(
        empresa_id: UUID,
        current_empresa_id: UUID,
        db: Session,
        fecha_inicio: datetime | None = None,
        fecha_fin: datetime | None = None,
    ) -> list[SaleRecordDTO]:
        """Return immutable historical sales records for the authorized tenant."""
        return _internal_service.list_company_sales(
            empresa_id=empresa_id,
            current_empresa_id=current_empresa_id,
            db=db,
            fecha_inicio=fecha_inicio,
            fecha_fin=fecha_fin,
        )

    @staticmethod
    def obtener_actividad_ventas(
        empresa_id: UUID,
        db: Session,
        fecha: str | None = None,
        usuario_id: UUID | None = None,
    ) -> list[SaleRecordDTO]:
        """Return chronological LIFO sales activity for a commercial day in Colombia."""
        return _internal_service.list_sales_activity(
            empresa_id=empresa_id,
            db=db,
            fecha=fecha,
            usuario_id=usuario_id,
        )
