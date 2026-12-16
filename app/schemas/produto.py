from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, PlainSerializer

# Preço sai como número no JSON (299.9) e não como string ("299.90").
PrecoSaida = Annotated[Decimal, PlainSerializer(float, return_type=float, when_used="json")]


class ProdutoBase(BaseModel):
    nome: str = Field(min_length=1, max_length=150)
    descricao: str | None = None
    preco: Decimal = Field(gt=0, max_digits=10, decimal_places=2)
    estoque: int = Field(default=0, ge=0)
    categoria: str | None = Field(default=None, max_length=80)
    imagem_url: str | None = Field(default=None, max_length=500)


class ProdutoCreate(ProdutoBase):
    pass


class ProdutoUpdate(ProdutoBase):
    # None = não altera. Permite reativar um produto desativado.
    ativo: bool | None = None


class ProdutoOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nome: str
    descricao: str | None
    preco: PrecoSaida
    estoque: int
    categoria: str | None
    imagem_url: str | None
    ativo: bool


class ProdutoListagem(BaseModel):
    itens: list[ProdutoOut]
    total: int
    pagina: int
    limite: int
