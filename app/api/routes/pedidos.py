from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.pedido import PagamentoCreate, PagamentoCriadoOut, PedidoCreate, PedidoOut
from app.services import pedido as service
from app.services.pagamento import ProvedorPagamento, obter_provedor

router = APIRouter(prefix="/pedidos", tags=["pedidos"])


def get_provedor() -> ProvedorPagamento:
    return obter_provedor()


@router.post("", response_model=PedidoOut, status_code=status.HTTP_201_CREATED)
def criar_pedido(dados: PedidoCreate, db: Session = Depends(get_db)):
    return service.criar(db, dados)


@router.get("/{pedido_id}", response_model=PedidoOut)
def consultar_pedido(pedido_id: int, db: Session = Depends(get_db)):
    return service.obter(db, pedido_id)


@router.post(
    "/{pedido_id}/pagamento",
    response_model=PagamentoCriadoOut,
    status_code=status.HTTP_201_CREATED,
)
def iniciar_pagamento(
    pedido_id: int,
    dados: PagamentoCreate,
    db: Session = Depends(get_db),
    provedor: ProvedorPagamento = Depends(get_provedor),
):
    return service.iniciar_pagamento(db, pedido_id, dados, provedor)
