import threading
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models import Cliente, ItemPedido, Pedido, Produto
from app.services.pagamento import TOKEN_CARTAO_RECUSADO
from tests.conftest import TEST_DATABASE_URL


def produto(db, nome="Aviator", preco="100.00", estoque=10, ativo=True):
    p = Produto(nome=nome, preco=Decimal(preco), estoque=estoque, ativo=ativo)
    db.add(p)
    db.commit()
    db.refresh(p)
    return p


def cliente_json(**extra):
    return {"nome": "Maria Silva", "email": "maria@example.com", "telefone": "88999990000", **extra}


def pedir(client, itens, **extra):
    return client.post("/pedidos", json={"cliente": cliente_json(), "itens": itens, **extra})


def estoque(db, produto_id):
    db.expire_all()
    return db.get(Produto, produto_id).estoque


# ---------- criação e total ----------
def test_criar_pedido(client, db):
    p = produto(db, preco="150.00", estoque=5)
    r = pedir(client, [{"produto_id": p.id, "quantidade": 2}])
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["status"] == "pendente"
    assert body["total"] == 300.0
    assert body["pagamentos"] == []
    assert body["itens"] == [
        {"produto_id": p.id, "nome": "Aviator", "quantidade": 2, "preco_unitario": 150.0, "subtotal": 300.0}
    ]
    assert estoque(db, p.id) == 3


def test_total_com_varios_itens_e_centavos(client, db):
    a = produto(db, "A", "33.33")
    b = produto(db, "B", "0.10")
    c = produto(db, "C", "199.90")
    r = pedir(
        client,
        [
            {"produto_id": a.id, "quantidade": 3},  # 99.99
            {"produto_id": b.id, "quantidade": 3},  # 0.30 (sem erro de float)
            {"produto_id": c.id, "quantidade": 2},  # 399.80
        ],
    )
    assert r.status_code == 201
    assert r.json()["total"] == 500.09


def test_total_ignora_valores_enviados_pelo_front(client, db):
    p = produto(db, preco="100.00")
    r = client.post(
        "/pedidos",
        json={
            "cliente": cliente_json(),
            "itens": [{"produto_id": p.id, "quantidade": 1, "preco": 0.01, "preco_unitario": 0.01}],
            "total": 0.01,
        },
    )
    assert r.status_code == 201
    assert r.json()["total"] == 100.0
    assert r.json()["itens"][0]["preco_unitario"] == 100.0


def test_preco_do_item_fica_congelado_no_pedido(client, db):
    p = produto(db, preco="100.00")
    pedido_id = pedir(client, [{"produto_id": p.id, "quantidade": 1}]).json()["id"]
    p.preco = Decimal("999.00")
    db.commit()
    body = client.get(f"/pedidos/{pedido_id}").json()
    assert body["total"] == 100.0
    assert body["itens"][0]["preco_unitario"] == 100.0


def test_itens_repetidos_sao_somados(client, db):
    p = produto(db, preco="10.00", estoque=5)
    r = pedir(client, [{"produto_id": p.id, "quantidade": 2}, {"produto_id": p.id, "quantidade": 3}])
    assert r.status_code == 201
    assert len(r.json()["itens"]) == 1
    assert r.json()["itens"][0]["quantidade"] == 5
    assert estoque(db, p.id) == 0


def test_cliente_criado_e_reaproveitado_pelo_email(client, db):
    p = produto(db)
    pedir(client, [{"produto_id": p.id, "quantidade": 1}])
    client.post(
        "/pedidos",
        json={"cliente": cliente_json(nome="Outro Nome", email="MARIA@example.com"),
              "itens": [{"produto_id": p.id, "quantidade": 1}]},
    )
    clientes = db.query(Cliente).all()
    assert len(clientes) == 1
    assert clientes[0].nome == "Maria Silva"  # não sobrescrito
    assert db.query(Pedido).count() == 2


# ---------- estoque ----------
def test_estoque_insuficiente_409_e_nao_altera_nada(client, db):
    a = produto(db, "A", estoque=5)
    b = produto(db, "B", estoque=1)
    r = pedir(client, [{"produto_id": a.id, "quantidade": 2}, {"produto_id": b.id, "quantidade": 2}])
    assert r.status_code == 409
    assert "B" in r.json()["detail"]
    assert estoque(db, a.id) == 5  # o item que tinha estoque também não foi descontado
    assert estoque(db, b.id) == 1
    assert db.query(Pedido).count() == 0
    assert db.query(ItemPedido).count() == 0
    assert db.query(Cliente).count() == 0


def test_estoque_exato_e_aceito_e_zera(client, db):
    p = produto(db, estoque=3)
    assert pedir(client, [{"produto_id": p.id, "quantidade": 3}]).status_code == 201
    assert estoque(db, p.id) == 0
    assert pedir(client, [{"produto_id": p.id, "quantidade": 1}]).status_code == 409


def test_itens_repetidos_validam_a_soma(client, db):
    p = produto(db, estoque=4)
    r = pedir(client, [{"produto_id": p.id, "quantidade": 3}, {"produto_id": p.id, "quantidade": 3}])
    assert r.status_code == 409
    assert estoque(db, p.id) == 4


def test_produto_inexistente_ou_inativo_422(client, db):
    ok = produto(db, "Ok", estoque=5)
    off = produto(db, "Off", ativo=False)
    assert pedir(client, [{"produto_id": 9999, "quantidade": 1}]).status_code == 422
    r = pedir(client, [{"produto_id": ok.id, "quantidade": 1}, {"produto_id": off.id, "quantidade": 1}])
    assert r.status_code == 422
    assert estoque(db, ok.id) == 5


@pytest.mark.parametrize(
    "itens",
    [[], [{"produto_id": 1, "quantidade": 0}], [{"produto_id": 1, "quantidade": -1}], [{"produto_id": 0, "quantidade": 1}]],
)
def test_itens_invalidos_422(client, db, itens):
    produto(db)
    assert pedir(client, itens).status_code == 422


@pytest.mark.parametrize("cliente", [{"nome": "", "email": "a@b.com"}, {"nome": "Ana", "email": "ruim"}])
def test_cliente_invalido_422(client, db, cliente):
    p = produto(db)
    r = client.post("/pedidos", json={"cliente": cliente, "itens": [{"produto_id": p.id, "quantidade": 1}]})
    assert r.status_code == 422


@pytest.mark.skipif(not TEST_DATABASE_URL, reason="concorrência real só faz sentido no PostgreSQL")
def test_ultimo_item_nao_e_vendido_duas_vezes(client, db):
    p = produto(db, estoque=1)
    codigos = []

    def comprar(i):
        with TestClient(app) as c:
            r = c.post(
                "/pedidos",
                json={
                    "cliente": cliente_json(email=f"c{i}@example.com"),
                    "itens": [{"produto_id": p.id, "quantidade": 1}],
                },
            )
            codigos.append(r.status_code)

    threads = [threading.Thread(target=comprar, args=(i,)) for i in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(codigos) == [201] + [409] * 7
    assert estoque(db, p.id) == 0


# ---------- consulta ----------
def test_consultar_pedido(client, db):
    p = produto(db)
    pedido_id = pedir(client, [{"produto_id": p.id, "quantidade": 1}]).json()["id"]
    r = client.get(f"/pedidos/{pedido_id}")
    assert r.status_code == 200
    assert r.json()["id"] == pedido_id


def test_consulta_publica_nao_expoe_dados_pessoais(client, db):
    p = produto(db)
    pedido_id = pedir(client, [{"produto_id": p.id, "quantidade": 1}]).json()["id"]
    texto = client.get(f"/pedidos/{pedido_id}").text
    assert "maria@example.com" not in texto
    assert "Maria Silva" not in texto
    assert "cliente" not in texto


def test_consultar_inexistente_404(client):
    assert client.get("/pedidos/999").status_code == 404


# ---------- pagamento ----------
def novo_pedido(client, db, estoque_=5):
    p = produto(db, preco="200.00", estoque=estoque_)
    return pedir(client, [{"produto_id": p.id, "quantidade": 1}]).json()["id"]


def pagar(client, pedido_id, **corpo):
    return client.post(f"/pedidos/{pedido_id}/pagamento", json=corpo)


def test_pagamento_pix_fica_pendente_com_codigo(client, db):
    pid = novo_pedido(client, db)
    r = pagar(client, pid, metodo="pix")
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["metodo"] == "pix"
    assert body["status"] == "pendente"
    assert body["valor"] == 200.0
    assert body["pix_copia_e_cola"]
    assert body["referencia_externa"].startswith("mock_")
    assert body["pedido_status"] == "pendente"


def test_pagamento_cartao_aprovado_marca_pedido_como_pago(client, db):
    pid = novo_pedido(client, db)
    r = pagar(client, pid, metodo="cartao", cartao_token="tok_visa")
    assert r.status_code == 201
    assert r.json()["status"] == "aprovado"
    assert r.json()["pix_copia_e_cola"] is None
    assert r.json()["pedido_status"] == "pago"
    assert client.get(f"/pedidos/{pid}").json()["status"] == "pago"


def test_cartao_recusado_mantem_pedido_pendente_e_permite_nova_tentativa(client, db):
    pid = novo_pedido(client, db)
    r = pagar(client, pid, metodo="cartao", cartao_token=TOKEN_CARTAO_RECUSADO)
    assert r.status_code == 201
    assert r.json()["status"] == "recusado"
    assert r.json()["pedido_status"] == "pendente"

    r = pagar(client, pid, metodo="cartao", cartao_token="tok_outro")
    assert r.json()["status"] == "aprovado"
    pagamentos = client.get(f"/pedidos/{pid}").json()["pagamentos"]
    assert [p["status"] for p in pagamentos] == ["recusado", "aprovado"]


def test_nova_tentativa_cancela_pix_em_aberto(client, db):
    pid = novo_pedido(client, db)
    pagar(client, pid, metodo="pix")
    pagar(client, pid, metodo="cartao", cartao_token="tok_visa")
    pagamentos = client.get(f"/pedidos/{pid}").json()["pagamentos"]
    assert [p["status"] for p in pagamentos] == ["cancelado", "aprovado"]


def test_pagar_pedido_ja_pago_409(client, db):
    pid = novo_pedido(client, db)
    pagar(client, pid, metodo="cartao", cartao_token="tok_visa")
    assert pagar(client, pid, metodo="pix").status_code == 409


def test_pagar_pedido_inexistente_404(client):
    assert pagar(client, 999, metodo="pix").status_code == 404


@pytest.mark.parametrize(
    "corpo", [{"metodo": "cartao"}, {"metodo": "boleto"}, {}, {"metodo": "cartao", "cartao_token": ""}]
)
def test_pagamento_invalido_422(client, db, corpo):
    pid = novo_pedido(client, db)
    assert pagar(client, pid, **corpo).status_code == 422


def test_provedor_e_substituivel(client, db):
    """O endpoint depende da interface ProvedorPagamento, não do simulado."""
    from app.api.routes.pedidos import get_provedor
    from app.models.enums import StatusPagamento
    from app.services.pagamento import ResultadoCobranca

    class Falso:
        def cobrar(self, *, pedido_id, valor, metodo, cartao_token):
            assert valor == Decimal("200.00")
            return ResultadoCobranca(status=StatusPagamento.APROVADO, referencia="real_123")

    pid = novo_pedido(client, db)
    app.dependency_overrides[get_provedor] = lambda: Falso()
    r = pagar(client, pid, metodo="pix")
    assert r.json()["referencia_externa"] == "real_123"
    assert r.json()["pedido_status"] == "pago"
