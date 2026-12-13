from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.exceptions import NaoEncontradoError, RegraNegocioError
from app.models import Produto
from app.schemas.produto import ProdutoCreate, ProdutoUpdate


def listar(
    db: Session,
    *,
    pagina: int,
    limite: int,
    categoria: str | None = None,
    preco_min: Decimal | None = None,
    preco_max: Decimal | None = None,
    busca: str | None = None,
) -> tuple[list[Produto], int]:
    if preco_min is not None and preco_max is not None and preco_min > preco_max:
        raise RegraNegocioError("preco_min não pode ser maior que preco_max.")

    filtros = [Produto.ativo.is_(True)]
    if categoria:
        filtros.append(func.lower(Produto.categoria) == categoria.strip().lower())
    if preco_min is not None:
        filtros.append(Produto.preco >= preco_min)
    if preco_max is not None:
        filtros.append(Produto.preco <= preco_max)
    if busca and busca.strip():
        filtros.append(Produto.nome.icontains(busca.strip(), autoescape=True))

    total = db.scalar(select(func.count()).select_from(Produto).where(*filtros)) or 0
    itens = db.scalars(
        select(Produto)
        .where(*filtros)
        .order_by(Produto.id)
        .offset((pagina - 1) * limite)
        .limit(limite)
    ).all()
    return list(itens), total


def obter_ativo(db: Session, produto_id: int) -> Produto:
    """Visão pública: produto desativado é tratado como inexistente."""
    produto = db.get(Produto, produto_id)
    if produto is None or not produto.ativo:
        raise NaoEncontradoError("Produto não encontrado.")
    return produto


def _obter(db: Session, produto_id: int) -> Produto:
    produto = db.get(Produto, produto_id)
    if produto is None:
        raise NaoEncontradoError("Produto não encontrado.")
    return produto


def criar(db: Session, dados: ProdutoCreate) -> Produto:
    produto = Produto(**dados.model_dump())
    db.add(produto)
    db.commit()
    db.refresh(produto)
    return produto


def atualizar(db: Session, produto_id: int, dados: ProdutoUpdate) -> Produto:
    produto = _obter(db, produto_id)
    for campo, valor in dados.model_dump().items():
        if campo == "ativo" and valor is None:
            continue
        setattr(produto, campo, valor)
    db.commit()
    db.refresh(produto)
    return produto


def desativar(db: Session, produto_id: int) -> None:
    produto = _obter(db, produto_id)
    produto.ativo = False
    db.commit()
