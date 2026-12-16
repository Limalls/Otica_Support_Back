from datetime import datetime
from decimal import Decimal

from sqlalchemy import DateTime, Enum, ForeignKey, Numeric, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base
from app.models.enums import MetodoPagamento, StatusPagamento


def _enum(cls, nome):
    return Enum(cls, name=nome, values_callable=lambda e: [m.value for m in e])


class Pagamento(Base):
    """Tentativa de pagamento de um pedido (um pedido pode ter várias)."""

    __tablename__ = "pagamentos"

    id: Mapped[int] = mapped_column(primary_key=True)
    pedido_id: Mapped[int] = mapped_column(
        ForeignKey("pedidos.id", ondelete="CASCADE"), nullable=False, index=True
    )
    metodo: Mapped[MetodoPagamento] = mapped_column(
        _enum(MetodoPagamento, "metodo_pagamento"), nullable=False
    )
    status: Mapped[StatusPagamento] = mapped_column(
        _enum(StatusPagamento, "status_pagamento"), nullable=False
    )
    valor: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    referencia_externa: Mapped[str | None] = mapped_column(String(100))
    pix_copia_e_cola: Mapped[str | None] = mapped_column(Text)
    criado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    pedido: Mapped["Pedido"] = relationship(back_populates="pagamentos")  # noqa: F821
