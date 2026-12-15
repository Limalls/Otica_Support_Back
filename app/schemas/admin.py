from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, field_validator

from app.core.timeutils import banco_para_local
from app.models.enums import StatusAgendamento, StatusPedido
from app.schemas.pedido import PedidoOut
from app.schemas.tipos import PrecoSaida


class ClienteAdmin(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nome: str
    email: str
    telefone: str | None


class PedidoResumoAdmin(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    status: StatusPedido
    total: PrecoSaida
    criado_em: datetime
    cliente: ClienteAdmin


class PedidoDetalheAdmin(PedidoOut):
    cliente: ClienteAdmin


class MudarStatusPedido(BaseModel):
    status: StatusPedido


class AgendamentoAdmin(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    status: StatusAgendamento
    data_hora: datetime
    observacao: str | None
    cliente: ClienteAdmin

    @field_validator("data_hora")
    @classmethod
    def _horario_local(cls, v: datetime) -> datetime:
        return banco_para_local(v)


class MudarStatusAgendamento(BaseModel):
    status: StatusAgendamento


class Contagem(BaseModel):
    total: int
    por_status: dict[str, int]


class ResumoDia(BaseModel):
    data: date
    pedidos: Contagem
    consultas: Contagem
    # Soma dos pedidos do dia já pagos (pago, enviado ou entregue).
    faturamento: PrecoSaida
