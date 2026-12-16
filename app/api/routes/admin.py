from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import require_owner
from app.core import timeutils
from app.core.database import get_db
from app.models.enums import StatusAgendamento, StatusPedido
from app.schemas.admin import (
    AgendamentoAdmin,
    MudarStatusAgendamento,
    MudarStatusPedido,
    PedidoDetalheAdmin,
    PedidoResumoAdmin,
    ResumoDia,
)
from app.schemas.tipos import Pagina
from app.services import admin as service

# Todas as rotas deste router exigem o login do dono.
router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(require_owner)])


@router.get("/pedidos", response_model=Pagina[PedidoResumoAdmin])
def listar_pedidos(
    pagina: int = Query(1, ge=1),
    limite: int = Query(20, ge=1, le=100),
    status: StatusPedido | None = None,
    data_inicio: date | None = Query(None, description="Criados a partir deste dia (inclusive)"),
    data_fim: date | None = Query(None, description="Criados até este dia (inclusive)"),
    db: Session = Depends(get_db),
):
    itens, total = service.listar_pedidos(
        db, pagina=pagina, limite=limite, status=status, data_inicio=data_inicio, data_fim=data_fim
    )
    return Pagina(itens=itens, total=total, pagina=pagina, limite=limite)


@router.get("/pedidos/{pedido_id}", response_model=PedidoDetalheAdmin)
def detalhar_pedido(pedido_id: int, db: Session = Depends(get_db)):
    return service.detalhar_pedido(db, pedido_id)


@router.patch("/pedidos/{pedido_id}/status", response_model=PedidoDetalheAdmin)
def mudar_status_pedido(pedido_id: int, dados: MudarStatusPedido, db: Session = Depends(get_db)):
    return service.mudar_status_pedido(db, pedido_id, dados.status)


@router.get("/agendamentos", response_model=Pagina[AgendamentoAdmin])
def listar_agendamentos(
    pagina: int = Query(1, ge=1),
    limite: int = Query(20, ge=1, le=100),
    status: StatusAgendamento | None = None,
    data: date | None = Query(None, description="Um dia específico"),
    data_inicio: date | None = None,
    data_fim: date | None = None,
    db: Session = Depends(get_db),
):
    itens, total = service.listar_agendamentos(
        db,
        pagina=pagina,
        limite=limite,
        status=status,
        data=data,
        data_inicio=data_inicio,
        data_fim=data_fim,
    )
    return Pagina(itens=itens, total=total, pagina=pagina, limite=limite)


@router.patch("/agendamentos/{agendamento_id}/status", response_model=AgendamentoAdmin)
def mudar_status_agendamento(
    agendamento_id: int, dados: MudarStatusAgendamento, db: Session = Depends(get_db)
):
    return service.mudar_status_agendamento(db, agendamento_id, dados.status)


@router.get("/resumo", response_model=ResumoDia)
def resumo(
    data: date | None = Query(None, description="Padrão: hoje (fuso da ótica)"),
    db: Session = Depends(get_db),
):
    return service.resumo_do_dia(db, data or timeutils.hoje_local())
