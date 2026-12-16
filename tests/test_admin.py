from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal

import pytest

from app.core import timeutils
from app.models import Agendamento, Cliente, ItemPedido, Pagamento, Pedido, Produto
from app.models.enums import (
    MetodoPagamento,
    StatusAgendamento,
    StatusPagamento,
    StatusPedido,
)


@pytest.fixture
def admin(client, auth_headers):
    """Cliente autenticado como dono."""
    client.headers.update(auth_headers)
    return client


def dia_local(dia: date, hh=12, mm=0) -> datetime:
    return datetime.combine(dia, time(hh, mm), tzinfo=timeutils.fuso()).astimezone(timezone.utc)


def novo_cliente(db, n=1):
    c = Cliente(nome=f"Cliente {n}", email=f"c{n}@example.com", telefone="8899999000" + str(n))
    db.add(c)
    db.flush()
    return c


def novo_pedido(db, cliente, *, status=StatusPedido.PENDENTE, total="100.00", quando=None, itens=()):
    pedido = Pedido(cliente=cliente, status=status, total=Decimal(total))
    if quando:
        pedido.criado_em = quando
    for produto, qtd in itens:
        pedido.itens.append(ItemPedido(produto=produto, quantidade=qtd, preco_unitario=produto.preco))
    db.add(pedido)
    db.commit()
    db.refresh(pedido)
    return pedido


def novo_agendamento(db, cliente, quando, status=StatusAgendamento.AGENDADO):
    ag = Agendamento(cliente=cliente, data_hora=quando, status=status, observacao="obs")
    db.add(ag)
    db.commit()
    db.refresh(ag)
    return ag


# ---------- 401 sem login ----------
ROTAS = [
    ("get", "/admin/pedidos", None),
    ("get", "/admin/pedidos/1", None),
    ("patch", "/admin/pedidos/1/status", {"status": "pago"}),
    ("patch", "/admin/pedidos/1/status", {"status": "invalido"}),  # 401 antes de validar o corpo
    ("get", "/admin/agendamentos", None),
    ("patch", "/admin/agendamentos/1/status", {"status": "confirmado"}),
    ("get", "/admin/resumo", None),
]


@pytest.mark.parametrize("metodo,url,corpo", ROTAS)
def test_todas_as_rotas_exigem_login(client, metodo, url, corpo):
    r = getattr(client, metodo)(url, **({"json": corpo} if corpo else {}))
    assert r.status_code == 401


@pytest.mark.parametrize("metodo,url,corpo", ROTAS[:3])
def test_token_invalido_tambem_401(client, metodo, url, corpo):
    r = getattr(client, metodo)(url, headers={"Authorization": "Bearer lixo"}, **({"json": corpo} if corpo else {}))
    assert r.status_code == 401


# ---------- pedidos: listagem ----------
def test_listar_pedidos_formato_e_ordem(admin, db):
    c = novo_cliente(db)
    a = novo_pedido(db, c, quando=dia_local(date(2026, 1, 10)))
    b = novo_pedido(db, c, quando=dia_local(date(2026, 1, 12)))
    body = admin.get("/admin/pedidos").json()
    assert body["total"] == 2 and body["pagina"] == 1 and body["limite"] == 20
    assert [i["id"] for i in body["itens"]] == [b.id, a.id]  # mais recente primeiro
    item = body["itens"][0]
    assert item["cliente"] == {"id": c.id, "nome": "Cliente 1", "email": "c1@example.com", "telefone": "88999990001"}
    assert item["status"] == "pendente" and item["total"] == 100.0


def test_listar_pedidos_filtro_status(admin, db):
    c = novo_cliente(db)
    novo_pedido(db, c, status=StatusPedido.PENDENTE)
    pago = novo_pedido(db, c, status=StatusPedido.PAGO)
    body = admin.get("/admin/pedidos", params={"status": "pago"}).json()
    assert [i["id"] for i in body["itens"]] == [pago.id]
    assert body["total"] == 1


def test_listar_pedidos_filtro_periodo_inclusivo(admin, db):
    c = novo_cliente(db)
    p1 = novo_pedido(db, c, quando=dia_local(date(2026, 3, 1), 0, 0))    # começo do dia 1
    p2 = novo_pedido(db, c, quando=dia_local(date(2026, 3, 5), 23, 59))  # fim do dia 5
    p3 = novo_pedido(db, c, quando=dia_local(date(2026, 3, 6), 0, 0))    # dia 6
    p0 = novo_pedido(db, c, quando=dia_local(date(2026, 2, 28), 23, 59))

    def ids(**params):
        return {i["id"] for i in admin.get("/admin/pedidos", params=params).json()["itens"]}

    assert ids(data_inicio="2026-03-01", data_fim="2026-03-05") == {p1.id, p2.id}
    assert ids(data_inicio="2026-03-06") == {p3.id}
    assert ids(data_fim="2026-02-28") == {p0.id}
    assert ids(data_inicio="2026-03-05", data_fim="2026-03-05") == {p2.id}


def test_listar_pedidos_periodo_invertido_422(admin):
    r = admin.get("/admin/pedidos", params={"data_inicio": "2026-03-10", "data_fim": "2026-03-01"})
    assert r.status_code == 422


def test_listar_pedidos_paginacao(admin, db):
    c = novo_cliente(db)
    for i in range(5):
        novo_pedido(db, c, quando=dia_local(date(2026, 1, 1 + i)))
    body = admin.get("/admin/pedidos", params={"pagina": 3, "limite": 2}).json()
    assert body["total"] == 5 and len(body["itens"]) == 1 and body["pagina"] == 3


@pytest.mark.parametrize("params", [{"status": "xyz"}, {"pagina": 0}, {"limite": 101}, {"data_inicio": "ontem"}])
def test_listar_pedidos_parametros_invalidos_422(admin, params):
    assert admin.get("/admin/pedidos", params=params).status_code == 422


# ---------- pedidos: detalhe ----------
def test_detalhe_do_pedido_com_itens_cliente_e_pagamentos(admin, db):
    c = novo_cliente(db)
    p = Produto(nome="Aviator", preco=Decimal("50.00"), estoque=3)
    db.add(p)
    db.flush()
    pedido = novo_pedido(db, c, total="100.00", itens=[(p, 2)])
    db.add(Pagamento(pedido_id=pedido.id, metodo=MetodoPagamento.PIX, status=StatusPagamento.PENDENTE, valor=Decimal("100.00")))
    db.commit()
    body = admin.get(f"/admin/pedidos/{pedido.id}").json()
    assert body["cliente"]["email"] == "c1@example.com"
    assert body["itens"] == [
        {"produto_id": p.id, "nome": "Aviator", "quantidade": 2, "preco_unitario": 50.0, "subtotal": 100.0}
    ]
    assert body["pagamentos"][0]["metodo"] == "pix"


def test_detalhe_inexistente_404(admin):
    assert admin.get("/admin/pedidos/999").status_code == 404


# ---------- pedidos: mudança de status ----------
@pytest.mark.parametrize(
    "de,para",
    [
        (StatusPedido.PENDENTE, "pago"),
        (StatusPedido.PENDENTE, "cancelado"),
        (StatusPedido.PAGO, "enviado"),
        (StatusPedido.PAGO, "cancelado"),
        (StatusPedido.ENVIADO, "entregue"),
    ],
)
def test_transicoes_validas_de_pedido(admin, db, de, para):
    pedido = novo_pedido(db, novo_cliente(db), status=de)
    r = admin.patch(f"/admin/pedidos/{pedido.id}/status", json={"status": para})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == para


@pytest.mark.parametrize(
    "de,para",
    [
        (StatusPedido.PENDENTE, "enviado"),
        (StatusPedido.PENDENTE, "entregue"),
        (StatusPedido.PENDENTE, "pendente"),  # mesmo status
        (StatusPedido.PAGO, "pendente"),
        (StatusPedido.ENVIADO, "cancelado"),
        (StatusPedido.ENTREGUE, "pago"),
        (StatusPedido.CANCELADO, "pendente"),
        (StatusPedido.CANCELADO, "pago"),
    ],
)
def test_transicoes_invalidas_de_pedido_422(admin, db, de, para):
    pedido = novo_pedido(db, novo_cliente(db), status=de)
    r = admin.patch(f"/admin/pedidos/{pedido.id}/status", json={"status": para})
    assert r.status_code == 422
    db.expire_all()
    assert db.get(Pedido, pedido.id).status == de  # nada mudou


@pytest.mark.parametrize("corpo", [{"status": "voando"}, {}, {"status": None}])
def test_status_de_pedido_desconhecido_422(admin, db, corpo):
    pedido = novo_pedido(db, novo_cliente(db))
    assert admin.patch(f"/admin/pedidos/{pedido.id}/status", json=corpo).status_code == 422


def test_mudar_status_de_pedido_inexistente_404(admin):
    assert admin.patch("/admin/pedidos/999/status", json={"status": "pago"}).status_code == 404


def test_cancelar_pedido_devolve_estoque(admin, db):
    c = novo_cliente(db)
    a = Produto(nome="A", preco=Decimal("10"), estoque=1)
    b = Produto(nome="B", preco=Decimal("20"), estoque=0, ativo=False)  # inativo também recebe de volta
    db.add_all([a, b])
    db.flush()
    pedido = novo_pedido(db, c, itens=[(a, 2), (b, 3)])
    assert admin.patch(f"/admin/pedidos/{pedido.id}/status", json={"status": "cancelado"}).status_code == 200
    db.expire_all()
    assert db.get(Produto, a.id).estoque == 3
    assert db.get(Produto, b.id).estoque == 3


def test_estoque_nao_volta_duas_vezes(admin, db):
    a = Produto(nome="A", preco=Decimal("10"), estoque=0)
    db.add(a)
    db.flush()
    pedido = novo_pedido(db, novo_cliente(db), itens=[(a, 2)])
    admin.patch(f"/admin/pedidos/{pedido.id}/status", json={"status": "cancelado"})
    assert admin.patch(f"/admin/pedidos/{pedido.id}/status", json={"status": "cancelado"}).status_code == 422
    db.expire_all()
    assert db.get(Produto, a.id).estoque == 2


def test_confirmar_pagamento_manual_aprova_pix_pendente(admin, db):
    pedido = novo_pedido(db, novo_cliente(db))
    db.add(Pagamento(pedido_id=pedido.id, metodo=MetodoPagamento.PIX, status=StatusPagamento.PENDENTE, valor=Decimal("100")))
    db.commit()
    body = admin.patch(f"/admin/pedidos/{pedido.id}/status", json={"status": "pago"}).json()
    assert body["pagamentos"][0]["status"] == "aprovado"


def test_cancelar_pedido_cancela_pix_pendente(admin, db):
    pedido = novo_pedido(db, novo_cliente(db))
    db.add(Pagamento(pedido_id=pedido.id, metodo=MetodoPagamento.PIX, status=StatusPagamento.PENDENTE, valor=Decimal("100")))
    db.commit()
    body = admin.patch(f"/admin/pedidos/{pedido.id}/status", json={"status": "cancelado"}).json()
    assert body["pagamentos"][0]["status"] == "cancelado"


def test_fluxo_completo_cliente_e_dono(admin, db):
    """Cliente compra e paga pela API pública; o dono acompanha no painel."""
    p = Produto(nome="Aviator", preco=Decimal("250.00"), estoque=2)
    db.add(p)
    db.commit()
    pid = admin.post(
        "/pedidos",
        json={"cliente": {"nome": "Ana Souza", "email": "ana@example.com"}, "itens": [{"produto_id": p.id, "quantidade": 1}]},
    ).json()["id"]
    admin.post(f"/pedidos/{pid}/pagamento", json={"metodo": "cartao", "cartao_token": "tok_visa"})
    assert admin.get("/admin/pedidos", params={"status": "pago"}).json()["total"] == 1
    for novo in ("enviado", "entregue"):
        assert admin.patch(f"/admin/pedidos/{pid}/status", json={"status": novo}).status_code == 200
    assert admin.get(f"/admin/pedidos/{pid}").json()["cliente"]["email"] == "ana@example.com"


# ---------- agendamentos ----------
DIA = date(2026, 12, 14)  # segunda-feira


def test_listar_agendamentos_ordem_formato_e_horario_local(admin, db):
    c = novo_cliente(db)
    tarde = novo_agendamento(db, c, dia_local(DIA, 15))
    cedo = novo_agendamento(db, c, dia_local(DIA, 9))
    body = admin.get("/admin/agendamentos").json()
    assert [i["id"] for i in body["itens"]] == [cedo.id, tarde.id]  # por horário
    item = body["itens"][0]
    assert datetime.fromisoformat(item["data_hora"]) == dia_local(DIA, 9)
    assert datetime.fromisoformat(item["data_hora"]).utcoffset() == timedelta(hours=-3)
    assert item["cliente"]["nome"] == "Cliente 1" and item["observacao"] == "obs"


def test_listar_agendamentos_filtros(admin, db):
    c = novo_cliente(db)
    a = novo_agendamento(db, c, dia_local(DIA, 9))
    b = novo_agendamento(db, c, dia_local(DIA, 10), StatusAgendamento.CONFIRMADO)
    d = novo_agendamento(db, c, dia_local(DIA + timedelta(days=1), 9))
    e = novo_agendamento(db, c, dia_local(DIA + timedelta(days=3), 9), StatusAgendamento.CANCELADO)

    def ids(**params):
        return [i["id"] for i in admin.get("/admin/agendamentos", params=params).json()["itens"]]

    assert ids(status="confirmado") == [b.id]
    assert ids(data=DIA.isoformat()) == [a.id, b.id]
    assert ids(data=DIA.isoformat(), status="agendado") == [a.id]
    assert ids(data_inicio=DIA.isoformat(), data_fim=(DIA + timedelta(days=1)).isoformat()) == [a.id, b.id, d.id]
    assert ids(data_inicio=(DIA + timedelta(days=2)).isoformat()) == [e.id]
    assert ids(status="concluido") == []


def test_agendamentos_data_e_periodo_juntos_422(admin):
    r = admin.get("/admin/agendamentos", params={"data": "2026-12-14", "data_inicio": "2026-12-01"})
    assert r.status_code == 422


def test_agendamentos_paginacao(admin, db):
    c = novo_cliente(db)
    for h in range(9, 14):
        novo_agendamento(db, c, dia_local(DIA, h))
    body = admin.get("/admin/agendamentos", params={"limite": 2, "pagina": 3}).json()
    assert body["total"] == 5 and len(body["itens"]) == 1


@pytest.mark.parametrize(
    "de,para",
    [
        (StatusAgendamento.AGENDADO, "confirmado"),
        (StatusAgendamento.AGENDADO, "concluido"),
        (StatusAgendamento.AGENDADO, "cancelado"),
        (StatusAgendamento.CONFIRMADO, "concluido"),
        (StatusAgendamento.CONFIRMADO, "cancelado"),
    ],
)
def test_transicoes_validas_de_agendamento(admin, db, de, para):
    ag = novo_agendamento(db, novo_cliente(db), dia_local(DIA, 9), de)
    r = admin.patch(f"/admin/agendamentos/{ag.id}/status", json={"status": para})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == para and r.json()["cliente"]["nome"] == "Cliente 1"


@pytest.mark.parametrize(
    "de,para",
    [
        (StatusAgendamento.AGENDADO, "agendado"),
        (StatusAgendamento.CONFIRMADO, "agendado"),
        (StatusAgendamento.CONCLUIDO, "cancelado"),
        (StatusAgendamento.CONCLUIDO, "confirmado"),
        (StatusAgendamento.CANCELADO, "confirmado"),
        (StatusAgendamento.CANCELADO, "agendado"),
    ],
)
def test_transicoes_invalidas_de_agendamento_422(admin, db, de, para):
    ag = novo_agendamento(db, novo_cliente(db), dia_local(DIA, 9), de)
    assert admin.patch(f"/admin/agendamentos/{ag.id}/status", json={"status": para}).status_code == 422


def test_status_de_agendamento_desconhecido_422(admin, db):
    ag = novo_agendamento(db, novo_cliente(db), dia_local(DIA, 9))
    assert admin.patch(f"/admin/agendamentos/{ag.id}/status", json={"status": "x"}).status_code == 422


def test_mudar_status_de_agendamento_inexistente_404(admin):
    assert admin.patch("/admin/agendamentos/999/status", json={"status": "confirmado"}).status_code == 404


def test_cancelar_pelo_painel_libera_o_horario(admin, db):
    ag = novo_agendamento(db, novo_cliente(db), dia_local(date(2026, 12, 21), 10))  # segunda futura
    admin.patch(f"/admin/agendamentos/{ag.id}/status", json={"status": "cancelado"})
    horarios = admin.get("/agendamentos/horarios", params={"data": "2026-12-21"}).json()["horarios"]
    assert any(datetime.fromisoformat(h) == dia_local(date(2026, 12, 21), 10) for h in horarios)


# ---------- resumo ----------
def test_resumo_do_dia(admin, db):
    c = novo_cliente(db)
    dia = date(2026, 5, 4)
    quando = dia_local(dia, 11)
    novo_pedido(db, c, status=StatusPedido.PAGO, total="100.50", quando=quando)
    novo_pedido(db, c, status=StatusPedido.ENVIADO, total="200.00", quando=quando)
    novo_pedido(db, c, status=StatusPedido.ENTREGUE, total="50.25", quando=quando)
    novo_pedido(db, c, status=StatusPedido.PENDENTE, total="999.00", quando=quando)   # não fatura
    novo_pedido(db, c, status=StatusPedido.CANCELADO, total="999.00", quando=quando)  # não fatura
    novo_pedido(db, c, status=StatusPedido.PAGO, total="777.00", quando=dia_local(dia + timedelta(days=1), 9))  # outro dia
    novo_agendamento(db, c, dia_local(dia, 9))
    novo_agendamento(db, c, dia_local(dia, 10), StatusAgendamento.CONFIRMADO)
    novo_agendamento(db, c, dia_local(dia, 11), StatusAgendamento.CANCELADO)
    novo_agendamento(db, c, dia_local(dia + timedelta(days=1), 9))  # outro dia

    body = admin.get("/admin/resumo", params={"data": dia.isoformat()}).json()
    assert body["data"] == "2026-05-04"
    assert body["faturamento"] == 350.75
    assert body["pedidos"]["total"] == 5
    assert body["pedidos"]["por_status"] == {"pendente": 1, "pago": 1, "enviado": 1, "entregue": 1, "cancelado": 1}
    assert body["consultas"]["total"] == 3
    assert body["consultas"]["por_status"] == {"agendado": 1, "confirmado": 1, "cancelado": 1, "concluido": 0}


def test_resumo_dia_vazio_tem_zeros(admin):
    body = admin.get("/admin/resumo", params={"data": "2026-05-04"}).json()
    assert body["faturamento"] == 0
    assert body["pedidos"]["total"] == 0 and body["consultas"]["total"] == 0
    assert set(body["pedidos"]["por_status"].values()) == {0}


def test_resumo_padrao_e_hoje(admin, db):
    c = novo_cliente(db)
    novo_pedido(db, c, status=StatusPedido.PAGO, total="10.00", quando=timeutils.agora())
    body = admin.get("/admin/resumo").json()
    assert body["data"] == timeutils.hoje_local().isoformat()
    assert body["faturamento"] == 10.0


def test_resumo_respeita_o_fuso_da_otica(admin, db):
    """23:30 em Brasília já é o dia seguinte em UTC, mas pertence ao dia local."""
    c = novo_cliente(db)
    novo_pedido(db, c, status=StatusPedido.PAGO, total="10.00", quando=dia_local(date(2026, 5, 4), 23, 30))
    assert admin.get("/admin/resumo", params={"data": "2026-05-04"}).json()["pedidos"]["total"] == 1
    assert admin.get("/admin/resumo", params={"data": "2026-05-05"}).json()["pedidos"]["total"] == 0


def test_resumo_data_invalida_422(admin):
    assert admin.get("/admin/resumo", params={"data": "amanha"}).status_code == 422
