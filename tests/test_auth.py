from datetime import datetime, timedelta, timezone

import jwt
import pytest

from app.core import security
from app.core.config import settings
from app.models import Usuario
from scripts import criar_dono
from tests.conftest import EMAIL_DONO, SENHA_DONO


def login(client, email=EMAIL_DONO, senha=SENHA_DONO):
    return client.post("/auth/login", json={"email": email, "senha": senha})


# ---------- login ----------
def test_login_ok(client, dono):
    r = login(client)
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"access_token", "token_type"}
    assert body["token_type"] == "bearer"
    assert security.ler_token(body["access_token"]) == dono.id


def test_login_email_nao_diferencia_maiusculas(client, dono):
    assert login(client, email=EMAIL_DONO.upper()).status_code == 200


def test_login_senha_errada_401(client, dono):
    r = login(client, senha="senha-errada")
    assert r.status_code == 401
    assert "access_token" not in r.json()


def test_login_email_inexistente_401_com_mesma_mensagem(client, dono):
    a = login(client, email="ninguem@otica.com")
    b = login(client, senha="errada")
    assert a.status_code == b.status_code == 401
    assert a.json() == b.json()  # não revela se o e-mail existe


def test_login_senha_muito_longa_401_e_nao_500(client, dono):
    assert login(client, senha="x" * 100).status_code == 401


@pytest.mark.parametrize("corpo", [{}, {"email": "nao-e-email", "senha": "x"}, {"email": EMAIL_DONO}])
def test_login_corpo_invalido_422(client, corpo):
    assert client.post("/auth/login", json=corpo).status_code == 422


def test_senha_nao_fica_em_texto_no_banco(dono):
    assert dono.senha_hash != SENHA_DONO
    assert dono.senha_hash.startswith("$2")  # bcrypt
    assert SENHA_DONO not in dono.senha_hash


def test_token_expira_conforme_configuracao(monkeypatch):
    monkeypatch.setattr(settings, "ACCESS_TOKEN_EXPIRE_MINUTES", 15)
    payload = jwt.decode(security.criar_token(1), settings.SECRET_KEY, algorithms=["HS256"])
    duracao = payload["exp"] - payload["iat"]
    assert duracao == 15 * 60


# ---------- rotas protegidas ----------
ROTAS_DE_ESCRITA = [
    ("post", "/produtos", {"nome": "X", "preco": 10}),
    ("put", "/produtos/1", {"nome": "X", "preco": 10}),
    ("delete", "/produtos/1", None),
]


@pytest.mark.parametrize("metodo,url,corpo", ROTAS_DE_ESCRITA)
def test_escrita_de_produtos_exige_login(client, metodo, url, corpo):
    r = getattr(client, metodo)(url, **({"json": corpo} if corpo else {}))
    assert r.status_code == 401
    assert r.headers["www-authenticate"] == "Bearer"


def test_leitura_de_produtos_continua_publica(client):
    assert client.get("/produtos").status_code == 200
    assert client.get("/produtos/1").status_code == 404  # 404, não 401


def test_escrita_com_token_valido(client, auth_headers):
    r = client.post("/produtos", json={"nome": "X", "preco": 10}, headers=auth_headers)
    assert r.status_code == 201


def _headers(token):
    return {"Authorization": f"Bearer {token}"}


def test_token_invalido_401(client):
    r = client.post("/produtos", json={"nome": "X", "preco": 10}, headers=_headers("lixo"))
    assert r.status_code == 401


def test_token_expirado_401(client, dono):
    agora = datetime.now(timezone.utc)
    token = jwt.encode(
        {"sub": str(dono.id), "iat": agora - timedelta(hours=2), "exp": agora - timedelta(hours=1)},
        settings.SECRET_KEY,
        algorithm="HS256",
    )
    r = client.post("/produtos", json={"nome": "X", "preco": 10}, headers=_headers(token))
    assert r.status_code == 401


def test_token_assinado_com_outra_chave_401(client, dono):
    agora = datetime.now(timezone.utc)
    token = jwt.encode(
        {"sub": str(dono.id), "exp": agora + timedelta(hours=1)}, "outra-chave" * 5, algorithm="HS256"
    )
    r = client.post("/produtos", json={"nome": "X", "preco": 10}, headers=_headers(token))
    assert r.status_code == 401


def test_token_sem_assinatura_alg_none_401(client, dono):
    agora = datetime.now(timezone.utc)
    token = jwt.encode(
        {"sub": str(dono.id), "exp": agora + timedelta(hours=1)}, key=None, algorithm="none"
    )
    r = client.post("/produtos", json={"nome": "X", "preco": 10}, headers=_headers(token))
    assert r.status_code == 401


def test_token_de_usuario_removido_401(client, db, dono, auth_headers):
    db.delete(dono)
    db.commit()
    r = client.post("/produtos", json={"nome": "X", "preco": 10}, headers=auth_headers)
    assert r.status_code == 401


def test_esquema_de_autorizacao_errado_401(client, auth_headers):
    token = auth_headers["Authorization"].split()[1]
    r = client.post(
        "/produtos", json={"nome": "X", "preco": 10}, headers={"Authorization": f"Basic {token}"}
    )
    assert r.status_code == 401


# ---------- script de criação do dono ----------
@pytest.fixture
def script(engine, monkeypatch):
    from sqlalchemy.orm import sessionmaker

    monkeypatch.setattr(criar_dono, "SessionLocal", sessionmaker(bind=engine))
    monkeypatch.setenv("DONO_SENHA", "uma-senha-forte-1")
    return criar_dono.main


def test_script_cria_usuario_que_consegue_logar(script, client, db):
    assert script(["--email", "Novo@Otica.com"]) == 0
    usuario = db.query(Usuario).one()
    assert usuario.email == "novo@otica.com"
    assert usuario.senha_hash != "uma-senha-forte-1"
    assert login(client, email="novo@otica.com", senha="uma-senha-forte-1").status_code == 200


def test_script_nao_sobrescreve_usuario_existente(script, db):
    assert script(["--email", "dono@otica.com"]) == 0
    assert script(["--email", "dono@otica.com"]) == 1
    assert db.query(Usuario).count() == 1


def test_script_redefine_senha(script, client, monkeypatch):
    script(["--email", "dono@otica.com"])
    monkeypatch.setenv("DONO_SENHA", "outra-senha-forte-2")
    assert script(["--email", "dono@otica.com", "--redefinir-senha"]) == 0
    assert login(client, email="dono@otica.com", senha="outra-senha-forte-2").status_code == 200
    assert login(client, email="dono@otica.com", senha="uma-senha-forte-1").status_code == 401


def test_script_recusa_senha_fraca_ou_email_invalido(script, monkeypatch, db):
    monkeypatch.setenv("DONO_SENHA", "curta")
    assert script(["--email", "dono@otica.com"]) == 1
    monkeypatch.setenv("DONO_SENHA", "x" * 80)
    assert script(["--email", "dono@otica.com"]) == 1
    monkeypatch.setenv("DONO_SENHA", "uma-senha-forte-1")
    assert script(["--email", "nao-e-email"]) == 1
    assert db.query(Usuario).count() == 0
