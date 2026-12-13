from datetime import date

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.schemas.agendamento import AgendamentoCreate, AgendamentoOut, HorariosLivres
from app.services import agendamento as service

router = APIRouter(prefix="/agendamentos", tags=["agendamentos"])


@router.get("/horarios", response_model=HorariosLivres)
def listar_horarios(
    data: date = Query(..., description="Dia desejado, no formato AAAA-MM-DD"),
    db: Session = Depends(get_db),
):
    return HorariosLivres(
        data=data,
        duracao_minutos=settings.DURACAO_CONSULTA_MIN,
        horarios=service.horarios_livres(db, data),
    )


@router.post("", response_model=AgendamentoOut, status_code=status.HTTP_201_CREATED)
def criar_agendamento(dados: AgendamentoCreate, db: Session = Depends(get_db)):
    return service.criar(db, dados)


@router.patch("/{agendamento_id}/cancelar", response_model=AgendamentoOut)
def cancelar_agendamento(agendamento_id: int, db: Session = Depends(get_db)):
    return service.cancelar(db, agendamento_id)
