"""Provedores de pagamento.

`ProvedorPagamento` é a interface que o restante do sistema conhece. Para usar
um gateway real (Mercado Pago, Stripe, Pagar.me...), crie uma classe com o
método `cobrar` e a retorne em `obter_provedor()`.
"""
from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol
from uuid import uuid4

from app.core.config import settings
from app.models.enums import MetodoPagamento, StatusPagamento

# No provedor simulado, este token de cartão sempre é recusado.
TOKEN_CARTAO_RECUSADO = "tok_recusado"


@dataclass
class ResultadoCobranca:
    status: StatusPagamento
    referencia: str
    pix_copia_e_cola: str | None = None


class ProvedorPagamento(Protocol):
    def cobrar(
        self,
        *,
        pedido_id: int,
        valor: Decimal,
        metodo: MetodoPagamento,
        cartao_token: str | None,
    ) -> ResultadoCobranca: ...


class ProvedorSimulado:
    """Não fala com nenhum gateway.

    - Pix: fica pendente e devolve um código "copia e cola" falso.
    - Cartão: aprovado, exceto se o token for `tok_recusado`.
    """

    def cobrar(
        self,
        *,
        pedido_id: int,
        valor: Decimal,
        metodo: MetodoPagamento,
        cartao_token: str | None,
    ) -> ResultadoCobranca:
        referencia = f"mock_{uuid4().hex[:16]}"
        if metodo == MetodoPagamento.PIX:
            return ResultadoCobranca(
                status=StatusPagamento.PENDENTE,
                referencia=referencia,
                pix_copia_e_cola=f"00020126MOCKPIX{referencia}5303986540{valor:.2f}",
            )
        status = (
            StatusPagamento.RECUSADO
            if cartao_token == TOKEN_CARTAO_RECUSADO
            else StatusPagamento.APROVADO
        )
        return ResultadoCobranca(status=status, referencia=referencia)


def obter_provedor() -> ProvedorPagamento:
    if settings.PAGAMENTO_PROVEDOR == "mock":
        return ProvedorSimulado()
    raise RuntimeError(f"Provedor de pagamento desconhecido: {settings.PAGAMENTO_PROVEDOR}")
