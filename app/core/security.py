from datetime import datetime, timedelta, timezone
from functools import lru_cache

import bcrypt
import jwt

from app.core.config import settings

ALGORITMO = "HS256"
_MAX_BYTES_BCRYPT = 72


def senha_cabe_no_bcrypt(senha: str) -> bool:
    return len(senha.encode()) <= _MAX_BYTES_BCRYPT


def hash_senha(senha: str) -> str:
    if not senha_cabe_no_bcrypt(senha):
        raise ValueError("A senha deve ter no máximo 72 bytes.")
    return bcrypt.hashpw(senha.encode(), bcrypt.gensalt(rounds=settings.BCRYPT_ROUNDS)).decode()


def verificar_senha(senha: str, senha_hash: str) -> bool:
    try:
        return bcrypt.checkpw(senha.encode(), senha_hash.encode())
    except ValueError:  # senha longa demais ou hash malformado
        return False


@lru_cache
def _hash_falso() -> str:
    return hash_senha("hash-usado-para-igualar-o-tempo-de-resposta")


def gastar_tempo_de_verificacao() -> None:
    """Usado quando o e-mail não existe, para o login não revelar quais e-mails
    estão cadastrados pelo tempo de resposta."""
    verificar_senha("senha-qualquer", _hash_falso())


def criar_token(usuario_id: int) -> str:
    agora = datetime.now(timezone.utc)
    payload = {
        "sub": str(usuario_id),
        "iat": agora,
        "exp": agora + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES),
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=ALGORITMO)


def ler_token(token: str) -> int | None:
    """Devolve o id do usuário, ou None se o token for inválido ou estiver expirado."""
    try:
        payload = jwt.decode(
            token,
            settings.SECRET_KEY,
            algorithms=[ALGORITMO],
            options={"require": ["exp", "sub"]},
        )
        return int(payload["sub"])
    except (jwt.PyJWTError, ValueError, TypeError):
        return None
