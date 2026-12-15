from datetime import datetime
from decimal import Decimal

from pydantic import (
    AliasPath,
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    computed_field,
    field_validator,
    model_validator,
)

from app.models.enums import MetodoPagamento, StatusPagamento, StatusPedido
from app.schemas.tipos import PrecoSaida


# ---------- entrada ----------
class ClientePedido(BaseModel):
    nome: str = Field(min_length=2, max_length=150)
    email: EmailStr
    telefone: str | None = Field(default=None, max_length=30)

    @field_validator("nome")
    @classmethod
    def _nome_sem_espacos(cls, v: str) -> str:
        v = v.strip()
        if len(v) < 2:
            raise ValueError("Informe o nome.")
        return v


class ItemPedidoCreate(BaseModel):
    produto_id: int = Field(gt=0)
    quantidade: int = Field(ge=1, le=1000)


class PedidoCreate(BaseModel):
    # Preço e total NÃO são aceitos: o servidor sempre usa o preço do banco.
    cliente: ClientePedido
    itens: list[ItemPedidoCreate] = Field(min_length=1, max_length=50)


class PagamentoCreate(BaseModel):
    metodo: MetodoPagamento
    # Token gerado pelo front/gateway; o número do cartão nunca passa por aqui.
    cartao_token: str | None = Field(default=None, min_length=1, max_length=200)

    @model_validator(mode="after")
    def _cartao_exige_token(self) -> "PagamentoCreate":
        if self.metodo == MetodoPagamento.CARTAO and not self.cartao_token:
            raise ValueError("cartao_token é obrigatório para pagamento com cartão.")
        return self


# ---------- saída ----------
class ItemPedidoOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    produto_id: int
    nome: str = Field(validation_alias=AliasPath("produto", "nome"))
    quantidade: int
    preco_unitario: PrecoSaida

    @computed_field
    @property
    def subtotal(self) -> PrecoSaida:
        return (self.preco_unitario * self.quantidade).quantize(Decimal("0.01"))


class PagamentoOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    metodo: MetodoPagamento
    status: StatusPagamento
    valor: PrecoSaida
    referencia_externa: str | None
    pix_copia_e_cola: str | None
    criado_em: datetime


class PagamentoCriadoOut(PagamentoOut):
    pedido_status: StatusPedido = Field(validation_alias=AliasPath("pedido", "status"))


class PedidoOut(BaseModel):
    """Visão pública do pedido: sem dados pessoais do cliente."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    status: StatusPedido
    total: PrecoSaida
    criado_em: datetime
    itens: list[ItemPedidoOut]
    pagamentos: list[PagamentoOut]
