import importlib
from collections.abc import Iterator

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from enterprise_rag.db import Base, get_db
from enterprise_rag.job_service import (
    mark_job_completed,
    mark_job_processing,
)

main = importlib.import_module("enterprise_rag.main")


def test_upload_creates_job_and_status_is_permission_protected(
    monkeypatch, tmp_path,
) -> None:
    monkeypatch.setattr(main, "UPLOAD_DIR", tmp_path)
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    session_factory = sessionmaker(
        bind=engine,
        autoflush=False,
        expire_on_commit=False,
    )
    Base.metadata.create_all(engine)

    def override_get_db() -> Iterator[Session]:
        with session_factory() as session:
            yield session

    queued_job_ids: list[int] = []
    monkeypatch.setattr(
        main.ingest_document_task,
        "delay",
        lambda job_id: queued_job_ids.append(job_id),
    )

    app = main.app
    app.dependency_overrides[get_db] = override_get_db

    try:
        with TestClient(app) as client:
            def register(username: str) -> dict:
                response = client.post(
                    "/auth/register",
                    json={
                        "username": username,
                        "email": f"{username}@example.com",
                        "password": "strong-password",
                    },
                )
                assert response.status_code == 200
                return response.json()

            owner = register("job-owner")
            outsider = register("job-outsider")
            knowledge_base_id = owner["knowledge_bases"][0]["id"]
            owner_headers = {
                "Authorization": f"Bearer {owner['access_token']}",
            }
            outsider_headers = {
                "Authorization": f"Bearer {outsider['access_token']}",
            }

            uploaded = client.post(
                "/documents/upload",
                headers=owner_headers,
                data={"knowledge_base_id": str(knowledge_base_id)},
                files={
                    "file": (
                        "sample.txt",
                        "后台任务测试文本。",
                        "text/plain",
                    )
                },
            )

            assert uploaded.status_code == 202
            job_id = uploaded.json()["id"]
            assert uploaded.json()["status"] == "pending"
            assert queued_job_ids == [job_id]

            def upload_again(name, content, account=owner, headers=owner_headers):
                return client.post(
                    "/documents/upload", headers=headers,
                    data={"knowledge_base_id": account["knowledge_bases"][0]["id"]},
                    files={"file": (name, content, "text/plain")},
                )

            original = "后台任务测试文本。"
            assert upload_again("copy.txt", original).status_code == 409
            assert queued_job_ids == [job_id]
            assert upload_again("sample.txt", original, outsider, outsider_headers).status_code == 202
            assert len(list(tmp_path.iterdir())) == 2
            assert upload_again("sample.txt", "另一份内容").status_code == 202

            forbidden = client.get(
                f"/jobs/{job_id}",
                headers=outsider_headers,
            )
            assert forbidden.status_code == 403

            with session_factory() as session:
                mark_job_processing(session, job_id)
                from enterprise_rag.document_service import upsert_document_record
                upsert_document_record(
                    session, knowledge_base_id, owner["user_id"], uploaded.json()["document_id"],
                    "sample.txt", "sample.txt", "heading", 3,
                )
                mark_job_completed(
                    session=session,
                    job_id=job_id,
                    document_id="doc-123",
                    chunking_strategy="heading",
                    chunk_count=3,
                )

            status = client.get(
                f"/jobs/{job_id}",
                headers=owner_headers,
            )
            assert status.status_code == 200
            assert status.json()["status"] == "completed"
            assert status.json()["chunk_count"] == 3
            duplicate = upload_again("renamed.txt", original)
            assert duplicate.status_code == 409
            assert "sample.txt" in duplicate.json()["detail"]
            assert len(queued_job_ids) == 3
    finally:
        app.dependency_overrides.clear()
