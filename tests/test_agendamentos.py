from datetime import date, datetime, time, timedelta, timezone

import pytest
from sqlalchemy.exc import IntegrityError

from app.core import timeutils
from app.models import Agendamento, Cliente, StatusAgendamento


def segunda_futura() -> date:
    """Uma segunda-feira daqui a pelo menos 7 dias (dia útil e sempre no futuro)."""
    hoje = datetime.now(timeutils.fuso()).date()
    dias = (7 - hoje.weekday()) % 7 or 7
    return hoje + timedelta(days=dias + 7)


def local(dia: date, hh: int, mm: int = 0) -> datetime:
    return datetime.combine(dia, time(hh, mm), tzinfo=timeutils.fuso())


def corpo(dt: datetime, **extra):
    base = {
        "nome": "Maria Silva",
        "email": "maria@example.com",
        "telefone": "88999990000",
        "data_hora": dt.isoformat(),
        "observacao": "Primeira consulta",
    }
    return {**base, **extra}


def horarios(client, dia: date) -> list[str]:
    r = client.get("/agendamentos/horarios", params={"data": dia.isoformat()})
    assert r.status_code == 200, r.text
    return [datetime.fromisoformat(h).strftime("%H:%M") for h in r.json()["horarios"]]


# ---------- GET /agendamentos/horarios ----------
def test_horarios_do_dia(client):
    dia = segunda_futura()
    r = client.get("/agendamentos/horarios", params={"data": dia.isoformat()})
    body = r.json()
    assert body["data"] == dia.isoformat()
    assert body["duracao_minutos"] == 30
    hs = horarios(client, dia)
    assert len(hs) == 18
    assert hs[0] == "09:00" and hs[-1] == "17:30"


def test_horarios_devolve_datetime_com_fuso(client):
    dia = segunda_futura()
    primeiro = client.get("/agendamentos/horarios", params={"data": dia.isoformat()}).json()["horarios"][0]
    assert datetime.fromisoformat(primeiro).utcoffset() is not None


def test_horarios_dia_sem_atendimento_vazio(client):
    domingo = segunda_futura() + timedelta(days=6)
    assert horarios(client, domingo) == []


def test_horarios_exige_data(client):
    assert client.get("/agendamentos/horarios").status_code == 422


def test_duracao_configuravel(client, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "DURACAO_CONSULTA_MIN", 60)
    monkeypatch.setattr(settings, "HORARIO_ABERTURA", time(8, 0))
    monkeypatch.setattr(settings, "HORARIO_FECHAMENTO", time(12, 0))
    assert horarios(client, segunda_futura()) == ["08:00", "09:00", "10:00", "11:00"]


# ---------- POST /agendamentos ----------
def test_criar_agendamento_cria_cliente(client, db):
    dia = segunda_futura()
    r = client.post("/agendamentos", json=corpo(local(dia, 10)))
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["status"] == "agendado"
    assert body["observacao"] == "Primeira consulta"
    assert datetime.fromisoformat(body["data_hora"]) == local(dia, 10)

    cliente = db.query(Cliente).one()
    assert (cliente.nome, cliente.email, cliente.telefone) == ("Maria Silva", "maria@example.com", "88999990000")
    assert body["cliente_id"] == cliente.id
    assert "10:00" not in horarios(client, dia)


def test_horario_sem_fuso_e_horario_local(client):
    dia = segunda_futura()
    r = client.post("/agendamentos", json=corpo(local(dia, 10), data_hora=f"{dia}T10:00:00"))
    assert r.status_code == 201
    assert datetime.fromisoformat(r.json()["data_hora"]) == local(dia, 10)


def test_mesmo_email_reaproveita_cliente(client, db):
    dia = segunda_futura()
    a = client.post("/agendamentos", json=corpo(local(dia, 10))).json()
    b = client.post("/agendamentos", json=corpo(local(dia, 11), email="MARIA@example.com")).json()
    assert a["cliente_id"] == b["cliente_id"]
    assert db.query(Cliente).count() == 1


def test_resposta_nao_expoe_dados_do_cliente(client):
    dia = segunda_futura()
    body = client.post("/agendamentos", json=corpo(local(dia, 10))).json()
    assert set(body) == {"id", "cliente_id", "data_hora", "status", "observacao"}


def test_conflito_409(client):
    dia = segunda_futura()
    assert client.post("/agendamentos", json=corpo(local(dia, 10))).status_code == 201
    r = client.post("/agendamentos", json=corpo(local(dia, 10), email="outro@example.com"))
    assert r.status_code == 409
    assert "ocupado" in r.json()["detail"]


def test_conflito_com_mesmo_instante_em_outro_fuso(client):
    dia = segunda_futura()
    assert client.post("/agendamentos", json=corpo(local(dia, 10))).status_code == 201
    utc = local(dia, 10).astimezone(timezone.utc).isoformat()
    r = client.post("/agendamentos", json=corpo(local(dia, 10), email="b@example.com", data_hora=utc))
    assert r.status_code == 409


def test_passado_422(client):
    ontem = datetime.now(timeutils.fuso()).date() - timedelta(days=1)
    r = client.post("/agendamentos", json=corpo(local(ontem, 10)))
    assert r.status_code == 422
    assert "passado" in r.json()["detail"]


@pytest.mark.parametrize("hh,mm", [(8, 30), (8, 0), (18, 0), (17, 45), (23, 0)])
def test_fora_do_expediente_422(client, hh, mm):
    r = client.post("/agendamentos", json=corpo(local(segunda_futura(), hh, mm)))
    assert r.status_code == 422, r.text


def test_ultimo_horario_do_dia_e_valido(client):
    assert client.post("/agendamentos", json=corpo(local(segunda_futura(), 17, 30))).status_code == 201


@pytest.mark.parametrize("hh,mm", [(9, 10), (10, 15), (9, 59)])
def test_horario_desalinhado_422(client, hh, mm):
    r = client.post("/agendamentos", json=corpo(local(segunda_futura(), hh, mm)))
    assert r.status_code == 422


def test_dia_sem_atendimento_422(client):
    domingo = segunda_futura() + timedelta(days=6)
    assert client.post("/agendamentos", json=corpo(local(domingo, 10))).status_code == 422


@pytest.mark.parametrize(
    "campos",
    [{"email": "nao-e-email"}, {"nome": ""}, {"nome": "A"}, {"data_hora": "ontem"}],
)
def test_dados_invalidos_422(client, campos):
    assert client.post("/agendamentos", json=corpo(local(segunda_futura(), 10), **campos)).status_code == 422


def test_telefone_e_observacao_opcionais(client):
    dia = segunda_futura()
    payload = corpo(local(dia, 10))
    del payload["telefone"], payload["observacao"]
    assert client.post("/agendamentos", json=payload).status_code == 201


# ---------- PATCH /agendamentos/{id}/cancelar ----------
def test_cancelar_libera_o_horario(client):
    dia = segunda_futura()
    ag = client.post("/agendamentos", json=corpo(local(dia, 10))).json()
    assert "10:00" not in horarios(client, dia)

    r = client.patch(f"/agendamentos/{ag['id']}/cancelar")
    assert r.status_code == 200
    assert r.json()["status"] == "cancelado"
    assert "10:00" in horarios(client, dia)


def test_pode_remarcar_horario_cancelado(client):
    dia = segunda_futura()
    ag = client.post("/agendamentos", json=corpo(local(dia, 10))).json()
    client.patch(f"/agendamentos/{ag['id']}/cancelar")
    r = client.post("/agendamentos", json=corpo(local(dia, 10), email="novo@example.com"))
    assert r.status_code == 201


def test_cancelar_inexistente_404(client):
    assert client.patch("/agendamentos/999/cancelar").status_code == 404


def test_cancelar_duas_vezes_409(client):
    ag = client.post("/agendamentos", json=corpo(local(segunda_futura(), 10))).json()
    assert client.patch(f"/agendamentos/{ag['id']}/cancelar").status_code == 200
    assert client.patch(f"/agendamentos/{ag['id']}/cancelar").status_code == 409


def test_cancelar_concluido_409(client, db):
    ag = client.post("/agendamentos", json=corpo(local(segunda_futura(), 10))).json()
    row = db.get(Agendamento, ag["id"])
    row.status = StatusAgendamento.CONCLUIDO
    db.commit()
    assert client.patch(f"/agendamentos/{ag['id']}/cancelar").status_code == 409


# ---------- hoje: horários que já passaram não aparecem ----------
def test_horarios_de_hoje_omitem_os_passados(client, monkeypatch):
    dia = segunda_futura()
    fake_agora = local(dia, 13, 10).astimezone(timezone.utc)
    monkeypatch.setattr(timeutils, "agora", lambda: fake_agora)
    hs = horarios(client, dia)
    assert hs[0] == "13:30" and hs[-1] == "17:30"
    # e não aceita agendar um horário que já passou hoje
    assert client.post("/agendamentos", json=corpo(local(dia, 13))).status_code == 422
    assert client.post("/agendamentos", json=corpo(local(dia, 13, 30))).status_code == 201


# ---------- garantia no banco ----------
def test_banco_impede_dois_agendamentos_ativos_no_mesmo_horario(db):
    cliente = Cliente(nome="A", email="a@example.com")
    db.add(cliente)
    db.flush()
    quando = local(segunda_futura(), 10).astimezone(timezone.utc)
    db.add(Agendamento(cliente_id=cliente.id, data_hora=quando))
    db.commit()
    db.add(Agendamento(cliente_id=cliente.id, data_hora=quando))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_banco_permite_cancelado_no_mesmo_horario(db):
    cliente = Cliente(nome="A", email="a@example.com")
    db.add(cliente)
    db.flush()
    quando = local(segunda_futura(), 10).astimezone(timezone.utc)
    db.add(Agendamento(cliente_id=cliente.id, data_hora=quando, status=StatusAgendamento.CANCELADO))
    db.add(Agendamento(cliente_id=cliente.id, data_hora=quando))
    db.commit()
