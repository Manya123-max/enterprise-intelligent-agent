"""
Google Drive connector — browse folders/files and ingest into vector DB.
"""
from pathlib import Path
from typing import Optional
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from langchain_google_community import GoogleDriveLoader
from langchain.text_splitter import RecursiveCharacterTextSplitter

from app.agents.llm_factory import get_embeddings
from app.core.database import SessionLocal
from app.models.document import DocumentChunk
from app.core.config import settings

CHUNK_SIZE = 512
CHUNK_OVERLAP = 64

DRIVE_SCOPES = [
    "https://www.googleapis.com/auth/drive.readonly",
    "https://www.googleapis.com/auth/drive.file",
]

_MIME_LABELS = {
    "application/vnd.google-apps.folder": "Folder",
    "application/vnd.google-apps.document": "Google Doc",
    "application/vnd.google-apps.spreadsheet": "Google Sheet",
    "application/vnd.google-apps.presentation": "Google Slides",
    "application/pdf": "PDF",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "Word (.docx)",
    "text/plain": "Text",
    "text/csv": "CSV",
    "text/markdown": "Markdown",
}


def _load_gdrive_creds(credentials_path: Optional[str] = None) -> tuple[str, str, Credentials]:
    """Validate and return (credentials_path, token_path, refreshed Credentials)."""
    creds_path = credentials_path or settings.GOOGLE_CREDENTIALS_PATH
    if not creds_path or not Path(creds_path).exists():
        raise ValueError(f"Google credentials JSON not found at '{creds_path}'.")

    token_file = Path(creds_path).parent / "token.json"
    if not token_file.exists():
        raise ValueError(
            f"Google Drive OAuth token not found at '{token_file}'. "
            "Authorize google_credentials.json once to create credentials/token.json."
        )

    creds = Credentials.from_authorized_user_file(str(token_file), DRIVE_SCOPES)
    needs_scope_restore = False
    try:
        import json as _json
        stored_scopes = _json.loads(token_file.read_text()).get("scopes") or []
        if "https://www.googleapis.com/auth/drive.readonly" not in stored_scopes:
            needs_scope_restore = True
    except Exception:
        pass

    if (creds.expired or needs_scope_restore) and creds.refresh_token:
        creds.refresh(Request())
        token_file.write_text(creds.to_json())
    if not creds.valid:
        raise ValueError("Google Drive OAuth token is invalid or expired. Please re-authorize.")
    return str(creds_path), str(token_file), creds


def _drive_service(credentials_path: Optional[str] = None):
    creds_path, token_path, creds = _load_gdrive_creds(credentials_path)
    service = build("drive", "v3", credentials=creds, cache_discovery=False)
    return creds_path, token_path, creds, service


def list_gdrive_items(
    parent_id: str = "root",
    search: Optional[str] = None,
    credentials_path: Optional[str] = None,
) -> dict:
    """List folders and files in Google Drive with breadcrumbs for UI browsing."""
    _, _, _, service = _drive_service(credentials_path)
    folder_id = (parent_id or "root").strip()

    # Build breadcrumb trail up to 5 ancestors
    breadcrumbs = []
    if folder_id == "root" or search:
        breadcrumbs = [{"id": "root", "name": "My Drive"}]
    else:
        cursor = folder_id
        for _ in range(5):
            if cursor == "root":
                breadcrumbs.insert(0, {"id": "root", "name": "My Drive"})
                break
            try:
                meta = (
                    service.files()
                    .get(fileId=cursor, fields="id, name, parents", supportsAllDrives=True)
                    .execute()
                )
            except Exception:
                break
            breadcrumbs.insert(0, {"id": meta["id"], "name": meta.get("name", cursor)})
            parents = meta.get("parents") or []
            if not parents:
                break
            cursor = parents[0]
        if not breadcrumbs or (breadcrumbs[0]["id"] != "root" and breadcrumbs[0]["name"] != "My Drive"):
            breadcrumbs.insert(0, {"id": "root", "name": "My Drive"})

    if search and search.strip():
        escaped = search.strip().replace("'", "\\'")
        q = f"name contains '{escaped}' and trashed = false"
    else:
        q = f"'{folder_id}' in parents and trashed = false"

    resp = (
        service.files()
        .list(
            q=q,
            pageSize=100,
            orderBy="folder,name",
            fields="files(id, name, mimeType, size, modifiedTime, webViewLink)",
            supportsAllDrives=True,
            includeItemsFromAllDrives=True,
        )
        .execute()
    )

    items = []
    for f in resp.get("files", []):
        mtype = f.get("mimeType", "")
        is_folder = mtype == "application/vnd.google-apps.folder"
        items.append(
            {
                "id": f["id"],
                "name": f.get("name", f["id"]),
                "mime_type": mtype,
                "is_folder": is_folder,
                "kind": _MIME_LABELS.get(mtype, mtype.split("/")[-1].upper() if "/" in mtype else "File"),
                "size": int(f["size"]) if f.get("size") else None,
                "modified_time": f.get("modifiedTime"),
                "web_view_link": f.get("webViewLink"),
            }
        )

    return {
        "current_folder": breadcrumbs[-1] if breadcrumbs else {"id": folder_id, "name": "My Drive"},
        "breadcrumbs": breadcrumbs,
        "items": items,
    }


def load_gdrive_documents(
    folder_id: str = "",
    file_ids: Optional[list[str]] = None,
    credentials_path: Optional[str] = None,
) -> list:
    """Load LangChain Documents either for explicit file_ids or recursively from folder_id."""
    creds_path, token_path, creds, service = _drive_service(credentials_path)
    clean_ids = [fid.strip() for fid in (file_ids or []) if fid and fid.strip()]

    if clean_ids:
        loader = GoogleDriveLoader(
            file_ids=clean_ids,
            credentials=creds,
            credentials_path=creds_path,
            token_path=token_path,
        )
    elif folder_id:
        loader = GoogleDriveLoader(
            folder_id=folder_id,
            credentials=creds,
            credentials_path=creds_path,
            token_path=token_path,
            recursive=True,
        )
    else:
        raise ValueError("Provide either a Google Drive folder_id or one or more file_ids.")

    docs = loader.load()
    # Resolve human-friendly titles from Drive API when metadata only has URL
    name_cache: dict[str, str] = {}
    for d in docs:
        meta = d.metadata or {}
        if not meta.get("title") and meta.get("id"):
            fid = meta["id"]
            if fid not in name_cache:
                try:
                    info = service.files().get(fileId=fid, fields="name", supportsAllDrives=True).execute()
                    name_cache[fid] = info.get("name", "")
                except Exception:
                    name_cache[fid] = ""
            if name_cache[fid]:
                meta["title"] = name_cache[fid]
    return docs


def ingest_gdrive(
    connector_id: int,
    folder_id: str = "",
    file_ids: Optional[list[str]] = None,
    credentials_path: Optional[str] = None,
) -> dict:
    """Load docs from a Google Drive folder or selected file_ids → chunk → embed → store."""
    docs = load_gdrive_documents(
        folder_id=folder_id,
        file_ids=file_ids,
        credentials_path=credentials_path,
    )

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=CHUNK_SIZE,
        chunk_overlap=CHUNK_OVERLAP,
    )
    chunks = splitter.split_documents(docs)

    embeddings = get_embeddings()
    db = SessionLocal()

    ingested = 0
    try:
        db.query(DocumentChunk).filter(DocumentChunk.connector_id == connector_id).delete(synchronize_session=False)
        for i, chunk in enumerate(chunks):
            vector = embeddings.embed_query(chunk.page_content)
            metadata = chunk.metadata or {}
            source_name = metadata.get("title") or metadata.get("source", "Google Drive")

            db_chunk = DocumentChunk(
                connector_id=connector_id,
                source_name=source_name,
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

    return {"status": "success", "synced": ingested, "chunks_ingested": ingested, "docs_loaded": len(docs)}
