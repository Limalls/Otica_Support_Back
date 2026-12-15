from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.exceptions import ConflitoError, NaoEncontradoError, RegraNegocioError
from app.models import ItemPedido, Pagamento, Pedido, Produto
from app.models.enums import StatusPagamento, StatusPedido
from app.schemas.pedido import PagamentoCreate, PedidoCreate
from app.services import cliente as cliente_service
from app.services.pagamento import ProvedorPagamento

CENTAVOS = Decimal("0.01")
TOTAL_MAXIMO = Decimal("99999999.99")  # limite da coluna Numeric(10, 2)


def _com_relacoes(stmt):
    return stmt.options(
        selectinload(Pedido.itens).selectinload(ItemPedido.produto),
        selectinload(Pedido.pagamentos),
    )


def obter(db: Session, pedido_id: int) -> Pedido:
    pedido = db.scalar(_com_relacoes(select(Pedido).where(Pedido.id == pedido_id)))
    if pedido is None:
        raise NaoEncontradoError("Pedido não encontrado.")
    return pedido


def criar(db: Session, dados: PedidoCreate) -> Pedido:
    # Itens repetidos viram um só, para a checagem de estoque ser sobre o total pedido.
    quantidades: dict[int, int] = {}
    for item in dados.itens:
        quantidades[item.produto_id] = quantidades.get(item.produto_id, 0) + item.quantidade
    ids = sorted(quantidades)  # ordem fixa evita deadlock entre pedidos concorrentes

    # FOR UPDATE: trava as linhas até o commit, então dois pedidos simultâneos
    # pelo último item não conseguem vender o mesmo estoque duas vezes.
    produtos = {
        p.id: p
        for p in db.scalars(
            select(Produto).where(Produto.id.in_(ids)).order_by(Produto.id).with_for_update()
        )
    }

    indisponiveis = [i for i in ids if i not in produtos or not produtos[i].ativo]
    if indisponiveis:
        db.rollback()
        lista = ", ".join(str(i) for i in indisponiveis)
        raise RegraNegocioError(f"Produto(s) inexistente(s) ou indisponível(is): {lista}.")

    sem_estoque = [
        f"{produtos[i].nome} (pedido: {quantidades[i]}, disponível: {produtos[i].estoque})"
        for i in ids
        if produtos[i].estoque < quantidades[i]
    ]
    if sem_estoque:
        db.rollback()
        raise ConflitoError("Estoque insuficiente: " + "; ".join(sem_estoque) + ".")

    itens = []
    total = Decimal("0")
    for pid in ids:
        produto, qtd = produtos[pid], quantidades[pid]
        total += produto.preco * qtd
        produto.estoque -= qtd
        itens.append(ItemPedido(produto=produto, quantidade=qtd, preco_unitario=produto.preco))
    total = total.quantize(CENTAVOS)
    if total > TOTAL_MAXIMO:
        db.rollback()
        raise RegraNegocioError("O valor total do pedido excede o limite permitido.")

    cliente = cliente_service.obter_ou_criar(
        db,
        nome=dados.cliente.nome,
        email=dados.cliente.email,
        telefone=dados.cliente.telefone,
    )
    pedido = Pedido(cliente=cliente, itens=itens, total=total, status=StatusPedido.PENDENTE)
    db.add(pedido)
    db.commit()
    return obter(db, pedido.id)


def iniciar_pagamento(
    db: Session, pedido_id: int, dados: PagamentoCreate, provedor: ProvedorPagamento
) -> Pagamento:
    # Trava o pedido: duas chamadas simultâneas não pagam duas vezes.
    pedido = db.scalar(select(Pedido).where(Pedido.id == pedido_id).with_for_update())
    if pedido is None:
        raise NaoEncontradoError("Pedido não encontrado.")
    if pedido.status != StatusPedido.PENDENTE:
        db.rollback()
        raise ConflitoError(
            f"O pedido não está aguardando pagamento (status atual: {pedido.status.value})."
        )

    # Uma nova tentativa substitui qualquer Pix que ficou em aberto.
    for anterior in pedido.pagamentos:
        if anterior.status == StatusPagamento.PENDENTE:
            anterior.status = StatusPagamento.CANCELADO

    resultado = provedor.cobrar(
        pedido_id=pedido.id,
        valor=pedido.total,
        metodo=dados.metodo,
        cartao_token=dados.cartao_token,
    )
    pagamento = Pagamento(
        pedido=pedido,
        metodo=dados.metodo,
        status=resultado.status,
        valor=pedido.total,
        referencia_externa=resultado.referencia,
        pix_copia_e_cola=resultado.pix_copia_e_cola,
    )
    if resultado.status == StatusPagamento.APROVADO:
        pedido.status = StatusPedido.PAGO
    db.add(pagamento)
    db.commit()
    db.refresh(pagamento)
    return pagamento
