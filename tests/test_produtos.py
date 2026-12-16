import pytest


def novo(**extra):
    base = {"nome": "Ray-Ban Aviator", "preco": 599.9, "estoque": 5, "categoria": "sol"}
    return {**base, **extra}


def cadastrar(client, **extra):
    r = client.post("/produtos", json=novo(**extra))
    assert r.status_code == 201, r.text
    return r.json()


# ---------- criação ----------
def test_criar_produto(client):
    r = client.post("/produtos", json=novo(descricao="Clássico", imagem_url="http://x/y.jpg"))
    assert r.status_code == 201
    body = r.json()
    assert body["id"] > 0
    assert body["ativo"] is True
    assert body["preco"] == 599.9  # número, não string
    assert body["estoque"] == 5


def test_estoque_padrao_zero(client):
    r = client.post("/produtos", json={"nome": "X", "preco": 10})
    assert r.status_code == 201
    assert r.json()["estoque"] == 0


@pytest.mark.parametrize(
    "campos",
    [
        {"preco": 0},
        {"preco": -5},
        {"estoque": -1},
        {"nome": ""},
        {"preco": 10.999},  # mais de 2 casas decimais
    ],
)
def test_validacoes(client, campos):
    assert client.post("/produtos", json=novo(**campos)).status_code == 422


# ---------- listagem ----------
def test_listagem_formato_e_paginacao(client):
    for i in range(5):
        cadastrar(client, nome=f"Modelo {i}")
    r = client.get("/produtos", params={"pagina": 2, "limite": 2})
    assert r.status_code == 200
    body = r.json()
    assert body["total"] == 5
    assert body["pagina"] == 2
    assert body["limite"] == 2
    assert [p["nome"] for p in body["itens"]] == ["Modelo 2", "Modelo 3"]


def test_listagem_padrao_e_vazia(client):
    body = client.get("/produtos").json()
    assert body == {"itens": [], "total": 0, "pagina": 1, "limite": 12}


def test_listagem_so_ativos(client):
    p = cadastrar(client, nome="Some")
    cadastrar(client, nome="Fica")
    client.delete(f"/produtos/{p['id']}")
    body = client.get("/produtos").json()
    assert body["total"] == 1
    assert body["itens"][0]["nome"] == "Fica"


def test_filtro_categoria(client):
    cadastrar(client, nome="A", categoria="sol")
    cadastrar(client, nome="B", categoria="grau")
    nomes = [p["nome"] for p in client.get("/produtos", params={"categoria": "SOL"}).json()["itens"]]
    assert nomes == ["A"]


def test_filtro_preco(client):
    cadastrar(client, nome="Barato", preco=100)
    cadastrar(client, nome="Medio", preco=300)
    cadastrar(client, nome="Caro", preco=900)

    def nomes(**params):
        return [p["nome"] for p in client.get("/produtos", params=params).json()["itens"]]

    assert nomes(preco_min=200) == ["Medio", "Caro"]
    assert nomes(preco_max=300) == ["Barato", "Medio"]
    assert nomes(preco_min=200, preco_max=300) == ["Medio"]
    assert nomes(preco_min=300, preco_max=300) == ["Medio"]  # limites inclusivos


def test_preco_min_maior_que_max(client):
    r = client.get("/produtos", params={"preco_min": 500, "preco_max": 100})
    assert r.status_code == 422


def test_busca_por_nome(client):
    cadastrar(client, nome="Ray-Ban Aviator")
    cadastrar(client, nome="Oakley Holbrook")
    nomes = lambda b: [p["nome"] for p in client.get("/produtos", params={"busca": b}).json()["itens"]]
    assert nomes("aviator") == ["Ray-Ban Aviator"]
    assert nomes("ray") == ["Ray-Ban Aviator"]
    assert nomes("zzz") == []
    assert nomes("%") == []  # curinga do LIKE é escapado


def test_filtros_combinados_e_total(client):
    cadastrar(client, nome="Sol 1", categoria="sol", preco=100)
    cadastrar(client, nome="Sol 2", categoria="sol", preco=200)
    cadastrar(client, nome="Grau 1", categoria="grau", preco=200)
    body = client.get("/produtos", params={"categoria": "sol", "preco_min": 150, "limite": 1}).json()
    assert body["total"] == 1
    assert body["itens"][0]["nome"] == "Sol 2"


@pytest.mark.parametrize("params", [{"pagina": 0}, {"limite": 0}, {"limite": 101}])
def test_paginacao_invalida(client, params):
    assert client.get("/produtos", params=params).status_code == 422


# ---------- detalhe ----------
def test_detalhe(client):
    p = cadastrar(client)
    r = client.get(f"/produtos/{p['id']}")
    assert r.status_code == 200
    assert r.json()["nome"] == "Ray-Ban Aviator"


def test_detalhe_inexistente_404(client):
    assert client.get("/produtos/999").status_code == 404


def test_detalhe_de_desativado_404(client):
    p = cadastrar(client)
    client.delete(f"/produtos/{p['id']}")
    assert client.get(f"/produtos/{p['id']}").status_code == 404


# ---------- edição / desativação ----------
def test_editar(client):
    p = cadastrar(client)
    r = client.put(f"/produtos/{p['id']}", json=novo(nome="Novo nome", preco=450, estoque=0))
    assert r.status_code == 200
    body = r.json()
    assert (body["nome"], body["preco"], body["estoque"]) == ("Novo nome", 450, 0)
    assert body["ativo"] is True  # ativo omitido = inalterado


def test_editar_valida(client):
    p = cadastrar(client)
    assert client.put(f"/produtos/{p['id']}", json=novo(preco=0)).status_code == 422


def test_editar_inexistente_404(client):
    assert client.put("/produtos/999", json=novo()).status_code == 404


def test_desativar_nao_apaga_do_banco(client, db):
    from app.models import Produto

    p = cadastrar(client)
    r = client.delete(f"/produtos/{p['id']}")
    assert r.status_code == 204
    produto = db.get(Produto, p["id"])
    assert produto is not None and produto.ativo is False


def test_reativar_via_put(client):
    p = cadastrar(client)
    client.delete(f"/produtos/{p['id']}")
    r = client.put(f"/produtos/{p['id']}", json=novo(ativo=True))
    assert r.json()["ativo"] is True
    assert client.get(f"/produtos/{p['id']}").status_code == 200


def test_desativar_inexistente_404(client):
    assert client.delete("/produtos/999").status_code == 404
