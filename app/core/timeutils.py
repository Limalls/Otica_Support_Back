from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from app.core.config import settings


def fuso() -> ZoneInfo:
    return ZoneInfo(settings.TIMEZONE)


def agora() -> datetime:
    """Instante atual (UTC). Isolado aqui para poder ser trocado nos testes."""
    return datetime.now(timezone.utc)


def entrada_para_local(dt: datetime) -> datetime:
    """Data recebida do cliente: sem fuso significa horário local da ótica."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=fuso())
    return dt.astimezone(fuso())


def banco_para_utc(dt: datetime) -> datetime:
    """Data lida/gravada no banco: sem fuso (ex.: SQLite) significa UTC."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def banco_para_local(dt: datetime) -> datetime:
    return banco_para_utc(dt).astimezone(fuso())
