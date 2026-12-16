"""Cria (ou redefine a senha de) o usuário dono da ótica.

Uso:
    python -m scripts.criar_dono --email dono@otica.com
    python -m scripts.criar_dono --email dono@otica.com --redefinir-senha

A senha é pedida no terminal (sem aparecer na tela). Para automação, defina a
variável de ambiente DONO_SENHA. Evita-se receber a senha por argumento para
que ela não fique no histórico do shell.
"""
import argparse
import getpass
import os
import sys

from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy import select

from app.core.database import SessionLocal
from app.core.security import hash_senha, senha_cabe_no_bcrypt
from app.models import Usuario

SENHA_MIN = 8


def _ler_senha() -> str:
    senha = os.environ.get("DONO_SENHA")
    if senha:
        return senha
    senha = getpass.getpass("Senha: ")
    if getpass.getpass("Confirme a senha: ") != senha:
        raise SystemExit("As senhas não conferem.")
    return senha


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Cria o usuário dono da ótica.")
    parser.add_argument("--email", required=True)
    parser.add_argument(
        "--redefinir-senha",
        action="store_true",
        help="Se o usuário já existir, troca a senha em vez de falhar.",
    )
    args = parser.parse_args(argv)

    try:
        email = str(TypeAdapter(EmailStr).validate_python(args.email)).lower()
    except ValidationError:
        print("E-mail inválido.", file=sys.stderr)
        return 1

    senha = _ler_senha()
    if len(senha) < SENHA_MIN:
        print(f"A senha deve ter pelo menos {SENHA_MIN} caracteres.", file=sys.stderr)
        return 1
    if not senha_cabe_no_bcrypt(senha):
        print("A senha deve ter no máximo 72 bytes.", file=sys.stderr)
        return 1

    with SessionLocal() as db:
        usuario = db.scalar(select(Usuario).where(Usuario.email == email))
        if usuario is not None and not args.redefinir_senha:
            print(
                f"Já existe um usuário com o e-mail {email}. "
                "Use --redefinir-senha para trocar a senha.",
                file=sys.stderr,
            )
            return 1
        if usuario is None:
            db.add(Usuario(email=email, senha_hash=hash_senha(senha)))
            acao = "criado"
        else:
            usuario.senha_hash = hash_senha(senha)
            acao = "atualizado"
        db.commit()

    print(f"Usuário {email} {acao} com sucesso.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
