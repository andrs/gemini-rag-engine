import asyncio
import logging
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, File, HTTPException, UploadFile, status

from app.api.dependencies import (
    IngestionServiceDep,
    RepositoryDep,
    SettingsDep,
    VectorStoreDep,
)
from app.db.models import Document, DocumentStatus
from app.schemas.documents import DocumentDetail, DocumentRead, DocumentUploadResponse
from app.services.document_loader import DocumentLoader
from app.services.ingestion_service import IngestionError

router = APIRouter(prefix="/documents", tags=["documents"])
logger = logging.getLogger(__name__)


@router.post("/upload", response_model=DocumentUploadResponse, status_code=status.HTTP_201_CREATED)
async def upload_document(
    settings: SettingsDep,
    repository: RepositoryDep,
    ingestion_service: IngestionServiceDep,
    file: Annotated[UploadFile, File()],
) -> DocumentUploadResponse:
    # Path(...).name drops any directory part a client may send in the filename.
    filename = Path(file.filename or "uploaded_document").name
    if Path(filename).suffix.lower() not in DocumentLoader.supported_extensions:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported file type. Only .txt and .md files are supported.",
        )

    document = await repository.create_document(
        filename=filename,
        content_type=file.content_type or "application/octet-stream",
        file_path="",
    )
    file_path = settings.upload_dir / f"{document.id}_{filename}"
    try:
        content = await file.read()
        await asyncio.to_thread(_write_file, file_path, content)
        await repository.set_file_path(document, str(file_path))
    except Exception as exc:
        logger.exception("Could not store upload for document %s", document.id)
        await repository.update_document_status(document.id, DocumentStatus.FAILED)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Document upload failed.",
        ) from exc

    # index_document marks the document as failed before raising.
    # GeminiError is not caught here: app/api/errors.py turns it into 502/503/504.
    try:
        chunks_indexed = await ingestion_service.index_document(document)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except IngestionError as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc)) from exc

    return DocumentUploadResponse(
        document_id=document.id,
        filename=filename,
        chunks_indexed=chunks_indexed,
        status=document.status,
    )


@router.get("", response_model=list[DocumentRead])
async def list_documents(repository: RepositoryDep) -> list[Document]:
    return await repository.list_documents()


@router.get("/{document_id}", response_model=DocumentDetail)
async def get_document(document_id: str, repository: RepositoryDep) -> Document:
    document = await repository.get_document(document_id)
    if document is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
    return document


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(document_id: str, repository: RepositoryDep, vector_store: VectorStoreDep) -> None:
    document = await repository.get_document(document_id)
    if document is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")

    try:
        # Order matters: vectors first, then SQLite rows, then the file.
        # If a step fails, the document is still listed and can be deleted again.
        await vector_store.delete_by_document_id(document_id)
        await repository.delete_document(document_id)
        if document.file_path:
            await asyncio.to_thread(Path(document.file_path).unlink, missing_ok=True)
    except Exception as exc:
        logger.exception("Could not delete document %s", document_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Document deletion failed.",
        ) from exc


def _write_file(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
