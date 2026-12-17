"""
Google Drive connector — ingests files into vector DB.
"""
from pathlib import Path
from langchain_google_community import GoogleDriveLoader
from langchain.text_splitter import RecursiveCharacterTextSplitter
from app.agents.llm_factory import get_embeddings
from app.core.database import SessionLocal
from app.models.document import DocumentChunk
from app.core.config import settings


CHUNK_SIZE = 512
CHUNK_OVERLAP = 64


def ingest_gdrive(
    connector_id: int,
    folder_id: str,
    credentials_path: str = None,
) -> dict:
    """Load all docs from a Google Drive folder → chunk → embed → store."""
    creds = credentials_path or settings.GOOGLE_CREDENTIALS_PATH
    if not creds or not Path(creds).exists():
        raise ValueError(f"Google credentials JSON not found at '{creds}'.")

    token_file = Path(creds).parent / "token.json"
    if not token_file.exists():
        raise ValueError(
            f"Google Drive OAuth token not found at '{token_file}'. "
            "Authorize google_credentials.json once to create credentials/token.json."
        )

    loader = GoogleDriveLoader(
        folder_id=folder_id,
        credentials_path=creds,
        token_path=str(token_file),
        recursive=True,
    )
    docs = loader.load()

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=CHUNK_SIZE,
        chunk_overlap=CHUNK_OVERLAP,
    )
    chunks = splitter.split_documents(docs)

    embeddings = get_embeddings()
    db = SessionLocal()

    ingested = 0
    try:
        for i, chunk in enumerate(chunks):
            vector = embeddings.embed_query(chunk.page_content)
            metadata = chunk.metadata

            db_chunk = DocumentChunk(
                connector_id=connector_id,
                source_name=metadata.get("source", "Google Drive"),
                source_type="gdrive",
                source_url=metadata.get("source", ""),
                page_number=metadata.get("page", None),
                chunk_index=i,
                content=chunk.page_content,
                embedding=vector,
                chunk_metadata=metadata,
            )
            db.add(db_chunk)
            ingested += 1

        db.commit()
    finally:
        db.close()

    return {"status": "success", "chunks_ingested": ingested, "docs_loaded": len(docs)}
