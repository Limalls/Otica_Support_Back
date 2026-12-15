from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import security
from app.core.exceptions import AppError
from app.models import Usuario


class CredenciaisInvalidasError(AppError):
    status_code = 401


def autenticar(db: Session, email: str, senha: str) -> str:
    """Valida e-mail e senha e devolve um token de acesso."""
    usuario = db.scalar(select(Usuario).where(Usuario.email == email.strip().lower()))
    if usuario is None:
        security.gastar_tempo_de_verificacao()
        raise CredenciaisInvalidasError("E-mail ou senha incorretos.")
    if not security.verificar_senha(senha, usuario.senha_hash):
        raise CredenciaisInvalidasError("E-mail ou senha incorretos.")
    return security.criar_token(usuario.id)
