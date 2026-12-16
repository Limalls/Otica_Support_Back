from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import timeutils
from app.core.config import settings
from app.core.exceptions import ConflitoError, NaoEncontradoError, RegraNegocioError
from app.models import Agendamento, Cliente, StatusAgendamento
from app.schemas.agendamento import AgendamentoCreate

_MSG_OCUPADO = "Este horário já está ocupado."


def _expediente(dia: date) -> tuple[datetime, datetime]:
    tz = timeutils.fuso()
    return (
        datetime.combine(dia, settings.HORARIO_ABERTURA, tzinfo=tz),
        datetime.combine(dia, settings.HORARIO_FECHAMENTO, tzinfo=tz),
    )


def gerar_slots(dia: date) -> list[datetime]:
    """Todos os horários possíveis do dia (livres ou não), no fuso da ótica."""
    if dia.weekday() not in settings.dias_funcionamento:
        return []
    abertura, fechamento = _expediente(dia)
    passo = timedelta(minutes=settings.DURACAO_CONSULTA_MIN)
    slots = []
    atual = abertura
    while atual + passo <= fechamento:
        slots.append(atual)
        atual += passo
    return slots


def _ativos_no_periodo(db: Session, inicio: datetime, fim: datetime) -> set[datetime]:
    rows = db.scalars(
        select(Agendamento.data_hora).where(
            Agendamento.status != StatusAgendamento.CANCELADO,
            Agendamento.data_hora >= timeutils.banco_para_utc(inicio),
            Agendamento.data_hora < timeutils.banco_para_utc(fim),
        )
    ).all()
    return {timeutils.banco_para_utc(r) for r in rows}


def horarios_livres(db: Session, dia: date) -> list[datetime]:
    slots = gerar_slots(dia)
    if not slots:
        return []
    abertura, fechamento = _expediente(dia)
    ocupados = _ativos_no_periodo(db, abertura, fechamento)
    agora = timeutils.agora()
    return [s for s in slots if s > agora and timeutils.banco_para_utc(s) not in ocupados]


def _validar_horario(inicio: datetime) -> None:
    if inicio <= timeutils.agora():
        raise RegraNegocioError("Não é possível agendar um horário no passado.")

    dia = inicio.date()
    if dia.weekday() not in settings.dias_funcionamento:
        raise RegraNegocioError("A ótica não atende neste dia da semana.")

    abertura, fechamento = _expediente(dia)
    duracao = timedelta(minutes=settings.DURACAO_CONSULTA_MIN)
    if inicio < abertura or inicio + duracao > fechamento:
        raise RegraNegocioError(
            f"Horário fora do expediente "
            f"({settings.HORARIO_ABERTURA:%H:%M} às {settings.HORARIO_FECHAMENTO:%H:%M})."
        )

    desde_abertura = inicio - abertura
    if inicio.second or inicio.microsecond or desde_abertura % duracao:
        raise RegraNegocioError(
            f"Horário inválido: as consultas começam a cada "
            f"{settings.DURACAO_CONSULTA_MIN} minutos a partir das "
            f"{settings.HORARIO_ABERTURA:%H:%M}."
        )


def criar(db: Session, dados: AgendamentoCreate) -> Agendamento:
    inicio = timeutils.entrada_para_local(dados.data_hora)
    _validar_horario(inicio)
    inicio_utc = timeutils.banco_para_utc(inicio)

    ocupado = db.scalar(
        select(Agendamento.id).where(
            Agendamento.data_hora == inicio_utc,
            Agendamento.status != StatusAgendamento.CANCELADO,
        )
    )
    if ocupado is not None:
        raise ConflitoError(_MSG_OCUPADO)

    email = dados.email.strip().lower()
    cliente = db.scalar(select(Cliente).where(Cliente.email == email))
    if cliente is None:
        cliente = Cliente(nome=dados.nome, email=email, telefone=dados.telefone)
        db.add(cliente)

    agendamento = Agendamento(
        cliente=cliente,
        data_hora=inicio_utc,
        status=StatusAgendamento.AGENDADO,
        observacao=dados.observacao,
    )
    db.add(agendamento)
    try:
        db.commit()
    except IntegrityError:
        # Outra requisição reservou o mesmo horário no mesmo instante: o índice
        # único parcial do banco é a garantia final.
        db.rollback()
        raise ConflitoError(_MSG_OCUPADO)
    db.refresh(agendamento)
    return agendamento


def cancelar(db: Session, agendamento_id: int) -> Agendamento:
    agendamento = db.get(Agendamento, agendamento_id)
    if agendamento is None:
        raise NaoEncontradoError("Agendamento não encontrado.")
    if agendamento.status not in (StatusAgendamento.AGENDADO, StatusAgendamento.CONFIRMADO):
        raise ConflitoError(
            f"Não é possível cancelar um agendamento {agendamento.status.value}."
        )
    agendamento.status = StatusAgendamento.CANCELADO
    db.commit()
    db.refresh(agendamento)
    return agendamento
