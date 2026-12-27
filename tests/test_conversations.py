import importlib
import json

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from enterprise_rag.agent import AgentResult, AgentStep, AgentUsage
from enterprise_rag.db import Base, get_db


def test_private_conversation(monkeypatch):
    main = importlib.import_module("enterprise_rag.main")
    engine = create_engine(
        "sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(engine)

    def session():
        with Session(engine) as db:
            yield db

    class Agent:
        def run(self, question, history, on_step, on_delta, **kwargs):
            if question == "fail":
                raise RuntimeError()
            if question == "follow":
                assert history == [
                    {"role": "user", "content": "first"},
                    {"role": "assistant", "content": "答案"},
                ]
            step = AgentStep(1, "list_documents", {}, "ok", "完成", 3)
            on_step(step)
            on_delta("答案")
            return AgentResult("答案", [], [step], AgentUsage(), "completed", "ok", 4)

    monkeypatch.setattr(main, "get_agent", Agent)
    monkeypatch.setitem(main.app.dependency_overrides, get_db, session)
    with TestClient(main.app) as c:

        def register(name):
            r = c.post(
                "/auth/register",
                json={
                    "username": name,
                    "email": name + "@test.org",
                    "password": "password123",
                },
            ).json()
            return {"Authorization": "Bearer " + r["access_token"]}, r[
                "knowledge_bases"
            ][0]["id"]

        a, k = register("userone")
        b, _ = register("usertwo")
        base = f"/knowledge-bases/{k}"
        path = base + "/conversations"
        assert c.get(path, headers=b).status_code == 403
        assert c.post(
            base + "/members", headers=a, json={"username": "usertwo", "role": "viewer"}
        ).is_success

        def ask(q, cid=None):
            res = c.post(
                path + "/stream",
                headers=a,
                json={"question": q, "conversation_id": cid},
            )
            assert res.is_success, res.text
            return [
                json.loads(line[6:])
                for line in res.text.splitlines()
                if line.startswith("data: ")
            ]

        frames = ask("first")
        assert [p["type"] for p in frames] == ["start", "step", "delta", "done"]
        cid = frames[0]["data"]
        url = path + "/" + cid
        assert c.get(path, headers=b).json() == []
        assert c.get(url, headers=b).status_code == 404
        assert (
            c.post(
                path + "/stream",
                headers=b,
                json={"question": "test", "conversation_id": cid},
            ).status_code
            == 404
        )
        assert ask("follow", cid)[-1]["type"] == "done"

        def search(headers, term):
            return c.post(path + "/search", headers=headers, json={"query": term})

        for term in ("", "follow", "答案"):
            items = search(a, term).json()["items"]
            assert len(items) == 1 and items[0]["id"] == cid and items[0]["rounds"] == 2
            assert search(b, term).json()["items"] == []
        assert search(a, "%").json()["items"] == []
        assert c.delete(url, headers=b).status_code == 404
        other = c.post("/knowledge-bases", headers=a, json={"name": "other"}).json()[
            "id"
        ]
        other_path = f"/knowledge-bases/{other}/conversations"
        assert c.post(other_path + "/search", headers=a, json={}).json()["items"] == []
        assert c.get(other_path + "/" + cid, headers=a).status_code == 404
        assert c.delete(other_path + "/" + cid, headers=a).status_code == 404
        guest_id = c.get("/auth/me", headers=b).json()["user_id"]
        assert c.delete(base + f"/members/{guest_id}", headers=a).status_code == 204
        assert search(b, "").status_code == 403
        assert c.get(url, headers=b).status_code == 403
        assert ask("fail", cid)[-1]["type"] == "error"
        assert len(c.get(url, headers=a).json()) == 2
        assert c.get(path, headers=a).json() == [{"id": cid, "title": "first"}]
        assert c.delete(url, headers=a).status_code == 204
        assert c.get(path, headers=a).json() == []
