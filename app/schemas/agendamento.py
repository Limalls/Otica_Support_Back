from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.core.timeutils import banco_para_local
from app.models.enums import StatusAgendamento


class AgendamentoCreate(BaseModel):
    nome: str = Field(min_length=2, max_length=150)
    email: EmailStr
    telefone: str | None = Field(default=None, max_length=30)
    data_hora: datetime
    observacao: str | None = Field(default=None, max_length=1000)

    @field_validator("nome")
    @classmethod
    def _nome_sem_espacos(cls, v: str) -> str:
        v = v.strip()
        if len(v) < 2:
            raise ValueError("Informe o nome.")
        return v


class AgendamentoOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    cliente_id: int
    data_hora: datetime
    status: StatusAgendamento
    observacao: str | None

    @field_validator("data_hora")
    @classmethod
    def _horario_local(cls, v: datetime) -> datetime:
        return banco_para_local(v)


class HorariosLivres(BaseModel):
    data: date
    duracao_minutos: int
    horarios: list[datetime]
