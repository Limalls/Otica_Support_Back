from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.auth import LoginRequest, TokenOut
from app.services import auth as service

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=TokenOut)
def login(dados: LoginRequest, db: Session = Depends(get_db)):
    token = service.autenticar(db, dados.email, dados.senha)
    return TokenOut(access_token=token)
