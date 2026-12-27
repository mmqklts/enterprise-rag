from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from enterprise_rag.models import DocumentRecord, IngestionJob, User


def upsert_document_record(
    session: Session,
    knowledge_base_id: int,
    created_by: int,
    document_id: str,
    filename: str,
    stored_path: str,
    chunking_strategy: str,
    chunk_count: int,
) -> DocumentRecord:
    record = session.scalar(
        select(DocumentRecord).where(
            DocumentRecord.knowledge_base_id == knowledge_base_id,
            DocumentRecord.document_id == document_id,
        )
    )

    if record is None:
        record = DocumentRecord(
            knowledge_base_id=knowledge_base_id,
            created_by=created_by,
            document_id=document_id,
            filename=filename,
            stored_path=stored_path,
            chunking_strategy=chunking_strategy,
            chunk_count=chunk_count,
        )
        session.add(record)
    else:
        record.filename = filename
        record.stored_path = stored_path
        record.chunking_strategy = chunking_strategy
        record.chunk_count = chunk_count

    session.commit()
    session.refresh(record)
    return record


def list_document_records(
    session: Session,
    knowledge_base_id: int,
) -> list[tuple[DocumentRecord, str, datetime | None]]:
    # Jobs record receipt time; document creation happens after parsing.
    latest = (
        select(IngestionJob.document_id, func.max(IngestionJob.id).label("job_id"))
        .where(
            IngestionJob.knowledge_base_id == knowledge_base_id,
            IngestionJob.status == "completed",
        )
        .group_by(IngestionJob.document_id)
        .subquery()
    )
    rows = session.execute(
        select(DocumentRecord, User.username, IngestionJob.created_at)
        .select_from(DocumentRecord)
        .outerjoin(latest, latest.c.document_id == DocumentRecord.document_id)
        .outerjoin(IngestionJob, IngestionJob.id == latest.c.job_id)
        .join(User, User.id == func.coalesce(IngestionJob.created_by, DocumentRecord.created_by))
        .where(DocumentRecord.knowledge_base_id == knowledge_base_id)
        .order_by(func.coalesce(IngestionJob.created_at, DocumentRecord.created_at).desc(), DocumentRecord.id.desc())
    )
    return [(record, username, uploaded_at) for record, username, uploaded_at in rows]


def get_document_record(
    session: Session,
    knowledge_base_id: int,
    document_id: str,
) -> DocumentRecord:
    record = session.scalar(
        select(DocumentRecord).where(
            DocumentRecord.knowledge_base_id == knowledge_base_id,
            DocumentRecord.document_id == document_id,
        )
    )
    if record is None:
        raise LookupError("文档不存在")
    return record


def delete_document_record(
    session: Session,
    record: DocumentRecord,
) -> None:
    session.delete(record)
    session.commit()
