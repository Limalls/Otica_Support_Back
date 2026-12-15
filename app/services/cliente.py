from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Cliente


def obter_ou_criar(db: Session, *, nome: str, email: str, telefone: str | None) -> Cliente:
    """Reaproveita o cliente do mesmo e-mail (sem sobrescrever os dados dele,
    já que o pedido/agendamento é público) ou cria um novo. Não faz commit."""
    email = email.strip().lower()
    cliente = db.scalar(select(Cliente).where(Cliente.email == email))
    if cliente is None:
        cliente = Cliente(nome=nome, email=email, telefone=telefone)
        db.add(cliente)
    return cliente
