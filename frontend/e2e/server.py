"""Run only on loopback with a disposable in-memory database and a stub agent."""

import importlib
from pathlib import Path
from tempfile import TemporaryDirectory

import uvicorn
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import QueuePool

from enterprise_rag.agent import AgentResult, AgentStep, AgentUsage
from enterprise_rag.db import Base, get_db
from enterprise_rag.document_service import upsert_document_record
from enterprise_rag.job_service import mark_job_completed, mark_job_processing

main = importlib.import_module("enterprise_rag.main")
engine = create_engine(
    "sqlite:///file:workspace?mode=memory&cache=shared&uri=true",
    poolclass=QueuePool, connect_args={"check_same_thread": False}
)
Base.metadata.create_all(engine)


def db():
    with Session(engine, expire_on_commit=False) as session:
        yield session


class ExampleAgent:
    def run(self, history, on_step, on_delta, **kwargs):
        step = AgentStep(1, "list_documents", {}, "ok", "已检查", 2)
        on_step(step)
        answer = "连续回答" if history else "首轮回答"
        on_delta(answer)
        return AgentResult(
            answer, [], [step], AgentUsage(), "completed", "not_required", 4
        )


def complete_upload(job_id):
    with Session(engine, expire_on_commit=False) as session:
        job = mark_job_processing(session, job_id)
        upsert_document_record(
            session, job.knowledge_base_id, job.created_by, job.document_id,
            job.filename, job.stored_path, "test", 1,
        )
        mark_job_completed(session, job_id, job.document_id, "test", 1)


if __name__ == "__main__":
    main.app.dependency_overrides[get_db] = db
    main.get_agent = ExampleAgent
    main.ingest_document_task.delay = complete_upload
    with TemporaryDirectory() as uploads:
        main.UPLOAD_DIR = Path(uploads)
        uvicorn.run(main.app, host="127.0.0.1", port=18731)
