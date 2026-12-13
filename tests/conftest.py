"""Fixtures de teste.

Por padrão os testes usam SQLite em memória (zero configuração). Para rodar
contra o PostgreSQL de verdade, defina TEST_DATABASE_URL apontando para um banco
*exclusivo de testes* (as tabelas são apagadas e recriadas a cada teste):

    TEST_DATABASE_URL=postgresql+psycopg2://postgres:postgres@localhost:5432/otica_support_test pytest
"""
import os
from datetime import time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.core.database import get_db
from app.main import app
from app.models import Base

TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL")


@pytest.fixture(autouse=True)
def _config_padrao(monkeypatch):
    """Isola os testes de qualquer valor definido no .env."""
    monkeypatch.setattr(settings, "HORARIO_ABERTURA", time(9, 0))
    monkeypatch.setattr(settings, "HORARIO_FECHAMENTO", time(18, 0))
    monkeypatch.setattr(settings, "DURACAO_CONSULTA_MIN", 30)
    monkeypatch.setattr(settings, "TIMEZONE", "America/Sao_Paulo")
    monkeypatch.setattr(settings, "DIAS_FUNCIONAMENTO", "0,1,2,3,4,5")


@pytest.fixture
def engine():
    if TEST_DATABASE_URL:
        assert "test" in TEST_DATABASE_URL.rsplit("/", 1)[-1], (
            "TEST_DATABASE_URL deve apontar para um banco de testes (nome com 'test')."
        )
        eng = create_engine(TEST_DATABASE_URL)
    else:
        eng = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
    Base.metadata.drop_all(eng)
    Base.metadata.create_all(eng)
    yield eng
    Base.metadata.drop_all(eng)
    eng.dispose()


@pytest.fixture
def db(engine):
    Session = sessionmaker(bind=engine, autoflush=False)
    session = Session()
    yield session
    session.close()


@pytest.fixture
def client(engine):
    Session = sessionmaker(bind=engine, autoflush=False)

    def _get_db():
        session = Session()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = _get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
