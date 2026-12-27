import time

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from enterprise_rag.auth_routes import router
from enterprise_rag.db import Base, get_db
from enterprise_rag.models import User
from enterprise_rag.observability import RequestLoggingMiddleware
from enterprise_rag.recovery import issue


def test_recovery(monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "false")
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)

    def db():
        with Session(engine) as session:
            yield session

    app = FastAPI()
    app.include_router(router)
    app.add_middleware(RequestLoggingMiddleware)
    app.dependency_overrides[get_db] = db
    c = TestClient(app)
    data = {
        "username": "demo",
        "email": "demo@example.org",
        "password": "test-password",
    }

    def headers(response):
        return {"Authorization": "Bearer " + response.json()["access_token"]}

    first = headers(c.post("/auth/register", json=data))

    def login(p):
        return c.post(
            "/auth/login", json={"username": "DEMO@example.org", "password": p}
        )

    assert login(data["password"]).is_success

    def reset(code):
        return c.post(
            "/auth/reset-password",
            json={"username": "demo", "code": code, "new_password": "new-password"},
        )

    def generate(h, p):
        return c.post(
            "/auth/recovery-code", headers=h, json={"current_password": p}
        ).json()["code"]

    code = generate(first, data["password"])
    assert reset("wrong").status_code == 400
    assert reset(code).status_code == 204
    assert reset(code).status_code == 400
    assert c.get("/auth/me", headers=first).status_code == 401
    second = headers(login("new-password"))
    old = generate(second, "new-password")

    def change(p):
        return c.post(
            "/auth/change-password",
            headers=second,
            json={"current_password": p, "new_password": "third-password"},
        )

    assert change("wrong").status_code == 400
    assert change("new-password").status_code == 204
    assert reset(old).status_code == 400
    assert c.get("/auth/me", headers=second).status_code == 401
    assert login("third-password").is_success
    with Session(engine) as s:
        u = s.scalar(select(User))
        code = issue(s, u, reset=True)
        u.recovery_until = int(time.time()) - 1
        s.commit()
        assert reset(code).status_code == 400
        code = issue(s, u, reset=True)
    assert login("third-password").status_code == 401
    assert reset(code).status_code == 204
    assert login("new-password").is_success
