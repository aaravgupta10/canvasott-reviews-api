import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app import db as database
from app import tasks
from app.config import settings
from app.main import app


@pytest.fixture
def sessions(tmp_path, monkeypatch):
    engine = database.make_engine(f"sqlite:///{tmp_path / 'test.db'}")
    monkeypatch.setattr(database, "engine", engine)
    command.upgrade(Config("alembic.ini"), "head")
    factory = sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(tasks, "SessionLocal", factory)
    yield factory
    engine.dispose()


@pytest.fixture
def db(sessions):
    with sessions() as session:
        yield session


@pytest.fixture
def logs(monkeypatch):
    messages = []
    monkeypatch.setattr(tasks.log_access, "delay", messages.append)
    return messages


@pytest.fixture
def client(sessions, logs, monkeypatch):
    monkeypatch.setattr(settings, "openai_api_key", "")

    def override_db():
        with sessions() as session:
            yield session

    app.dependency_overrides[database.get_db] = override_db
    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.clear()
