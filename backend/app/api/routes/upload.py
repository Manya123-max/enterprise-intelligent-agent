"""
File upload endpoint — user uploads a file for in-session context.
File is chunked + embedded and stored with a session_id tag.
The orchestrator injects session chunks into RAG retrieval.
"""
import os
import uuid
import tempfile
from fastapi import APIRouter, Depends, UploadFile, File, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session
from docx import Document as DocxDocument
from langchain_core.documents import Document
from langchain.text_splitter import RecursiveCharacterTextSplitter
from langchain_community.document_loaders import (
    PyPDFLoader,
    TextLoader,
    UnstructuredWordDocumentLoader,
    CSVLoader,
)
from app.core.database import get_db
from app.core.security import get_current_user
from app.models.user import User
from app.models.document import DocumentChunk, Connector
from app.agents.llm_factory import get_embeddings

router = APIRouter(prefix="/upload", tags=["upload"])

SUPPORTED_EXTENSIONS = {
    ".pdf": "pdf",
    ".txt": "text",
    ".md": "text",
    ".docx": "docx",
    ".doc": "docx",
    ".csv": "csv",
}

MAX_FILE_SIZE_MB = 20


def get_or_create_session_connector(user_id: int, db: Session) -> int:
    """Each user has one 'session uploads' connector — get or create it."""
    name = f"session_uploads_user_{user_id}"
    connector = db.query(Connector).filter(Connector.name == name).first()
    if not connector:
        connector = Connector(
            name=name,
            source_type="session_upload",
            config={},
            allowed_roles=["admin", "analyst", "viewer"],
            created_by=user_id,
        )
        db.add(connector)
        db.commit()
        db.refresh(connector)
    return connector.id


def _load_docx(file_path: str) -> list[Document]:
    """Extract paragraph and table text from a .docx file offline via python-docx."""
    doc = DocxDocument(file_path)
    parts = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
    for table in doc.tables:
        for row in table.rows:
            row_text = " | ".join(cell.text.strip() for cell in row.cells if cell.text.strip())
            if row_text:
                parts.append(row_text)
    text = "\n\n".join(parts)
    return [Document(page_content=text, metadata={"source": file_path})] if text else []


def load_file(file_path: str, ext: str) -> list:
    """Load file into LangChain Document list."""
    if ext == ".pdf":
        loader = PyPDFLoader(file_path)
    elif ext in (".txt", ".md"):
        loader = TextLoader(file_path, encoding="utf-8")
    elif ext == ".docx":
        return _load_docx(file_path)
    elif ext == ".doc":
        loader = UnstructuredWordDocumentLoader(file_path)
    elif ext == ".csv":
        loader = CSVLoader(file_path)
    else:
        raise ValueError(f"Unsupported file type: {ext}")
    return loader.load()


@router.post("/")
async def upload_file(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    # Validate extension
    ext = os.path.splitext(file.filename)[1].lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise HTTPException(
            400,
            f"Unsupported file type '{ext}'. Supported: {list(SUPPORTED_EXTENSIONS.keys())}"
        )

    # Read + size check
    content = await file.read()
    size_mb = len(content) / (1024 * 1024)
    if size_mb > MAX_FILE_SIZE_MB:
        raise HTTPException(413, f"File too large ({size_mb:.1f} MB). Max: {MAX_FILE_SIZE_MB} MB")

    # Write to temp file for loaders that need a path
    with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as tmp:
        tmp.write(content)
        tmp_path = tmp.name

    try:
        docs = load_file(tmp_path, ext)
    except Exception as e:
        os.unlink(tmp_path)
        raise HTTPException(422, f"Could not parse file: {e}")
    finally:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)

    if not docs:
        raise HTTPException(422, "File appears to be empty or unreadable.")

    # Chunk + embed
    splitter = RecursiveCharacterTextSplitter(chunk_size=512, chunk_overlap=64)
    chunks = splitter.split_documents(docs)
    embeddings = get_embeddings()

    connector_id = get_or_create_session_connector(current_user.id, db)
    session_tag = str(uuid.uuid4())[:8]   # ties chunks to this upload session

    stored = 0
    for i, chunk in enumerate(chunks):
        vector = embeddings.embed_query(chunk.page_content)
        db_chunk = DocumentChunk(
            connector_id=connector_id,
            source_name=file.filename,
            source_type="session_upload",
            source_url=None,
            page_number=chunk.metadata.get("page", None),
            chunk_index=i,
            content=chunk.page_content,
            embedding=vector,
            chunk_metadata={
                "user_id": current_user.id,
                "session_tag": session_tag,
                "original_filename": file.filename,
            },
        )
        db.add(db_chunk)
        stored += 1

    db.commit()

    return {
        "filename": file.filename,
        "size_mb": round(size_mb, 2),
        "chunks_stored": stored,
        "connector_id": connector_id,
        "session_tag": session_tag,
        "message": f"File ingested. You can now ask questions about '{file.filename}'.",
    }


@router.delete("/session/{session_tag}")
def clear_session_upload(
    session_tag: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Remove all chunks for a specific uploaded file."""
    deleted = (
        db.query(DocumentChunk)
        .filter(
            DocumentChunk.chunk_metadata["session_tag"].astext == session_tag,
            DocumentChunk.chunk_metadata["user_id"].astext == str(current_user.id),
        )
        .delete(synchronize_session=False)
    )
    db.commit()
    return {"deleted_chunks": deleted, "session_tag": session_tag}


class GdriveImportRequest(BaseModel):
    file_ids: list[str]


@router.post("/gdrive")
def import_gdrive_files_to_session(
    req: GdriveImportRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Import selected Google Drive sub-documents directly into the user's chat session."""
    from app.connectors.gdrive import load_gdrive_documents

    clean_ids = [fid.strip() for fid in req.file_ids if fid and fid.strip()]
    if not clean_ids:
        raise HTTPException(400, "Select at least one Google Drive document to import.")

    connector_id = get_or_create_session_connector(current_user.id, db)
    splitter = RecursiveCharacterTextSplitter(chunk_size=512, chunk_overlap=64)
    embeddings = get_embeddings()
    imported = []

    for fid in clean_ids:
        try:
            docs = load_gdrive_documents(file_ids=[fid])
        except Exception as exc:
            raise HTTPException(400, f"Failed to load Google Drive file '{fid}': {exc}")

        if not docs:
            continue

        chunks = splitter.split_documents(docs)
        first_meta = docs[0].metadata or {}
        filename = first_meta.get("title") or first_meta.get("source") or f"GoogleDrive_{fid}"
        source_url = first_meta.get("source", "")
        session_tag = str(uuid.uuid4())[:8]

        stored = 0
        for i, chunk in enumerate(chunks):
            vector = embeddings.embed_query(chunk.page_content)
            meta = chunk.metadata or {}
            db.add(
                DocumentChunk(
                    connector_id=connector_id,
                    source_name=filename,
                    source_type="session_upload",
                    source_url=source_url,
                    page_number=meta.get("page", None),
                    chunk_index=i,
                    content=chunk.page_content,
                    embedding=vector,
                    chunk_metadata={
                        "user_id": current_user.id,
                        "session_tag": session_tag,
                        "original_filename": filename,
                        "gdrive_file_id": fid,
                    },
                )
            )
            stored += 1

        imported.append(
            {
                "file_id": fid,
                "filename": filename,
                "chunks_stored": stored,
                "connector_id": connector_id,
                "session_tag": session_tag,
            }
        )

    db.commit()
    return {"imported": imported}
