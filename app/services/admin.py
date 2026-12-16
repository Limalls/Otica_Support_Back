from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.core import timeutils
from app.core.exceptions import NaoEncontradoError, RegraNegocioError
from app.models import Agendamento, ItemPedido, Pedido, Produto
from app.models.enums import StatusAgendamento, StatusPagamento, StatusPedido
from app.services import pedido as pedido_service

# Transições permitidas. O que não está aqui é erro 422.
TRANSICOES_PEDIDO: dict[StatusPedido, set[StatusPedido]] = {
    StatusPedido.PENDENTE: {StatusPedido.PAGO, StatusPedido.CANCELADO},
    StatusPedido.PAGO: {StatusPedido.ENVIADO, StatusPedido.CANCELADO},
    StatusPedido.ENVIADO: {StatusPedido.ENTREGUE},
    StatusPedido.ENTREGUE: set(),
    StatusPedido.CANCELADO: set(),
}

# Agendamento cancelado não reabre: o horário pode já ter sido ocupado por outro.
TRANSICOES_AGENDAMENTO: dict[StatusAgendamento, set[StatusAgendamento]] = {
    StatusAgendamento.AGENDADO: {
        StatusAgendamento.CONFIRMADO,
        StatusAgendamento.CONCLUIDO,
        StatusAgendamento.CANCELADO,
    },
    StatusAgendamento.CONFIRMADO: {StatusAgendamento.CONCLUIDO, StatusAgendamento.CANCELADO},
    StatusAgendamento.CONCLUIDO: set(),
    StatusAgendamento.CANCELADO: set(),
}

STATUS_FATURAVEIS = (StatusPedido.PAGO, StatusPedido.ENVIADO, StatusPedido.ENTREGUE)


def _checar_periodo(inicio: date | None, fim: date | None) -> None:
    if inicio and fim and inicio > fim:
        raise RegraNegocioError("data_inicio não pode ser posterior a data_fim.")


def _validar_transicao(tabela: dict, atual, novo) -> None:
    if novo not in tabela[atual]:
        permitidos = ", ".join(sorted(s.value for s in tabela[atual])) or "nenhum"
        raise RegraNegocioError(
            f"Mudança de status inválida: de '{atual.value}' para '{novo.value}'. "
            f"Permitidos a partir de '{atual.value}': {permitidos}."
        )


# ---------- pedidos ----------
def listar_pedidos(
    db: Session,
    *,
    pagina: int,
    limite: int,
    status: StatusPedido | None,
    data_inicio: date | None,
    data_fim: date | None,
) -> tuple[list[Pedido], int]:
    _checar_periodo(data_inicio, data_fim)
    ini, lim = timeutils.intervalo_de_dias(data_inicio, data_fim)

    filtros = []
    if status:
        filtros.append(Pedido.status == status)
    if ini:
        filtros.append(Pedido.criado_em >= ini)
    if lim:
        filtros.append(Pedido.criado_em < lim)

    total = db.scalar(select(func.count()).select_from(Pedido).where(*filtros)) or 0
    itens = db.scalars(
        select(Pedido)
        .options(joinedload(Pedido.cliente))
        .where(*filtros)
        .order_by(Pedido.criado_em.desc(), Pedido.id.desc())
        .offset((pagina - 1) * limite)
        .limit(limite)
    ).all()
    return list(itens), total


def detalhar_pedido(db: Session, pedido_id: int) -> Pedido:
    pedido = pedido_service.obter(db, pedido_id)
    _ = pedido.cliente  # carrega o cliente
    return pedido


def mudar_status_pedido(db: Session, pedido_id: int, novo: StatusPedido) -> Pedido:
    pedido = db.scalar(select(Pedido).where(Pedido.id == pedido_id).with_for_update())
    if pedido is None:
        raise NaoEncontradoError("Pedido não encontrado.")
    try:
        _validar_transicao(TRANSICOES_PEDIDO, pedido.status, novo)
    except RegraNegocioError:
        db.rollback()
        raise

    if novo == StatusPedido.CANCELADO:
        # Devolve o estoque reservado na criação do pedido.
        quantidades = {i.produto_id: i.quantidade for i in pedido.itens}
        produtos = db.scalars(
            select(Produto)
            .where(Produto.id.in_(list(quantidades)))
            .order_by(Produto.id)
            .with_for_update()
        )
        for produto in produtos:
            produto.estoque += quantidades[produto.id]

    for pagamento in pedido.pagamentos:
        if pagamento.status == StatusPagamento.PENDENTE:
            if novo == StatusPedido.PAGO:  # dono confirmou o Pix manualmente
                pagamento.status = StatusPagamento.APROVADO
            elif novo == StatusPedido.CANCELADO:
                pagamento.status = StatusPagamento.CANCELADO

    pedido.status = novo
    db.commit()
    return detalhar_pedido(db, pedido_id)


# ---------- agendamentos ----------
def listar_agendamentos(
    db: Session,
    *,
    pagina: int,
    limite: int,
    status: StatusAgendamento | None,
    data: date | None,
    data_inicio: date | None,
    data_fim: date | None,
) -> tuple[list[Agendamento], int]:
    if data and (data_inicio or data_fim):
        raise RegraNegocioError("Use 'data' ou 'data_inicio'/'data_fim', não os dois.")
    if data:
        data_inicio = data_fim = data
    _checar_periodo(data_inicio, data_fim)
    ini, lim = timeutils.intervalo_de_dias(data_inicio, data_fim)

    filtros = []
    if status:
        filtros.append(Agendamento.status == status)
    if ini:
        filtros.append(Agendamento.data_hora >= ini)
    if lim:
        filtros.append(Agendamento.data_hora < lim)

    total = db.scalar(select(func.count()).select_from(Agendamento).where(*filtros)) or 0
    itens = db.scalars(
        select(Agendamento)
        .options(joinedload(Agendamento.cliente))
        .where(*filtros)
        .order_by(Agendamento.data_hora, Agendamento.id)
        .offset((pagina - 1) * limite)
        .limit(limite)
    ).all()
    return list(itens), total


def mudar_status_agendamento(
    db: Session, agendamento_id: int, novo: StatusAgendamento
) -> Agendamento:
    agendamento = db.scalar(
        select(Agendamento)
        .options(joinedload(Agendamento.cliente))
        .where(Agendamento.id == agendamento_id)
        .with_for_update(of=Agendamento)
    )
    if agendamento is None:
        raise NaoEncontradoError("Agendamento não encontrado.")
    try:
        _validar_transicao(TRANSICOES_AGENDAMENTO, agendamento.status, novo)
    except RegraNegocioError:
        db.rollback()
        raise
    agendamento.status = novo
    db.commit()
    db.refresh(agendamento)
    return agendamento


# ---------- resumo ----------
def resumo_do_dia(db: Session, dia: date) -> dict:
    ini, lim = timeutils.intervalo_de_dias(dia, dia)

    def contar(coluna_status, coluna_data, enum_cls) -> dict:
        linhas = db.execute(
            select(coluna_status, func.count())
            .where(coluna_data >= ini, coluna_data < lim)
            .group_by(coluna_status)
        ).all()
        por_status = {s.value: 0 for s in enum_cls}
        for status, qtd in linhas:
            por_status[status.value] = qtd
        return {"total": sum(por_status.values()), "por_status": por_status}

    faturamento = db.scalar(
        select(func.coalesce(func.sum(Pedido.total), 0)).where(
            Pedido.criado_em >= ini,
            Pedido.criado_em < lim,
            Pedido.status.in_(STATUS_FATURAVEIS),
        )
    )
    return {
        "data": dia,
        "pedidos": contar(Pedido.status, Pedido.criado_em, StatusPedido),
        "consultas": contar(Agendamento.status, Agendamento.data_hora, StatusAgendamento),
        "faturamento": Decimal(str(faturamento)).quantize(Decimal("0.01")),
    }
