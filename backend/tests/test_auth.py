import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db import Base, get_db
from app.main import app
from app.models import User
from app.security import hash_password


@pytest.fixture()
def client():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    Base.metadata.create_all(bind=engine)

    def override_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_db
    with TestingSession() as db:
        db.add(User(email="owner@example.com", password_hash=hash_password("long-password-123")))
        db.commit()

    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_owner_login_and_protected_me(client):
    login = client.post(
        "/api/auth/login",
        json={"email": "owner@example.com", "password": "long-password-123"},
    )
    assert login.status_code == 200
    token = login.json()["access_token"]

    response = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    assert response.json()["email"] == "owner@example.com"


def test_invalid_credentials(client):
    response = client.post(
        "/api/auth/login",
        json={"email": "owner@example.com", "password": "incorrect"},
    )
    assert response.status_code == 401


def test_protected_endpoint_rejects_missing_token(client):
    response = client.get("/api/auth/me")
    assert response.status_code == 401
