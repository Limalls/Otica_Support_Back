from decimal import Decimal

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.api.deps import require_owner
from app.core.database import get_db
from app.schemas.produto import ProdutoCreate, ProdutoListagem, ProdutoOut, ProdutoUpdate
from app.services import produto as service

router = APIRouter(prefix="/produtos", tags=["produtos"])


@router.get("", response_model=ProdutoListagem)
def listar_produtos(
    pagina: int = Query(1, ge=1),
    limite: int = Query(12, ge=1, le=100),
    categoria: str | None = None,
    preco_min: Decimal | None = Query(None, ge=0),
    preco_max: Decimal | None = Query(None, ge=0),
    busca: str | None = Query(None, description="Busca parcial pelo nome"),
    db: Session = Depends(get_db),
):
    itens, total = service.listar(
        db,
        pagina=pagina,
        limite=limite,
        categoria=categoria,
        preco_min=preco_min,
        preco_max=preco_max,
        busca=busca,
    )
    return ProdutoListagem(itens=itens, total=total, pagina=pagina, limite=limite)


@router.get("/{produto_id}", response_model=ProdutoOut)
def obter_produto(produto_id: int, db: Session = Depends(get_db)):
    return service.obter_ativo(db, produto_id)


@router.post(
    "",
    response_model=ProdutoOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_owner)],
)
def criar_produto(dados: ProdutoCreate, db: Session = Depends(get_db)):
    return service.criar(db, dados)


@router.put(
    "/{produto_id}", response_model=ProdutoOut, dependencies=[Depends(require_owner)]
)
def editar_produto(produto_id: int, dados: ProdutoUpdate, db: Session = Depends(get_db)):
    return service.atualizar(db, produto_id, dados)


@router.delete(
    "/{produto_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_owner)],
)
def desativar_produto(produto_id: int, db: Session = Depends(get_db)):
    service.desativar(db, produto_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
