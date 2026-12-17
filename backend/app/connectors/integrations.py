"""
Shared ingestion helpers + SaaS/web/object-storage connector adapters
(Web Crawler, Slack, Jira, Notion, SharePoint, Amazon S3).
"""
import re
import httpx
from langchain.text_splitter import RecursiveCharacterTextSplitter
from app.agents.llm_factory import get_embeddings
from app.core.database import SessionLocal
from app.models.document import DocumentChunk


def store_text_records(connector_id: int, source_type: str, records: list[dict]) -> dict:
    """Chunk, embed, and replace/store records for a connector with sync counts."""
    if not records:
        return {"synced": 0, "skipped": 0, "failed": 0}

    splitter = RecursiveCharacterTextSplitter(chunk_size=512, chunk_overlap=64)
    embeddings = get_embeddings()
    db = SessionLocal()
    synced = 0
    skipped = 0
    failed = 0
    try:
        db.query(DocumentChunk).filter(DocumentChunk.connector_id == connector_id).delete(synchronize_session=False)
        for rec in records:
            text = (rec.get("text") or "").strip()
            if not text:
                skipped += 1
                continue
            try:
                chunks = splitter.split_text(text)
                for idx, chunk in enumerate(chunks):
                    vector = embeddings.embed_query(chunk)
                    db.add(
                        DocumentChunk(
                            connector_id=connector_id,
                            source_name=rec.get("source_name", source_type),
                            source_type=source_type,
                            source_url=rec.get("source_url"),
                            page_number=None,
                            chunk_index=idx,
                            content=chunk,
                            embedding=vector,
                            chunk_metadata=rec.get("metadata", {}),
                        )
                    )
                    synced += 1
            except Exception:
                failed += 1
        db.commit()
    finally:
        db.close()

    return {"synced": synced, "skipped": skipped, "failed": failed}


def _strip_html(html: str) -> str:
    cleaned = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", html, flags=re.S | re.I)
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def ingest_web(connector_id: int, config: dict) -> dict:
    """Crawl one or more configured URLs and vectorize their text content."""
    urls = config.get("urls") or []
    if isinstance(urls, str):
        urls = [u.strip() for u in urls.split(",") if u.strip()]
    if config.get("url"):
        urls.append(config["url"].strip())
    if not urls:
        raise ValueError("Provide at least one URL in connector config ('url' or 'urls').")

    records = []
    failed = 0
    with httpx.Client(timeout=20.0, follow_redirects=True) as client:
        for url in urls:
            try:
                resp = client.get(url)
                resp.raise_for_status()
                text = _strip_html(resp.text)
                records.append({"source_name": url, "source_url": url, "text": text})
            except Exception:
                failed += 1

    res = store_text_records(connector_id, "web", records)
    res["failed"] += failed
    return res


def ingest_slack(connector_id: int, config: dict) -> dict:
    """Fetch recent messages from configured Slack channel IDs."""
    token = config.get("resolved_secret") or config.get("bot_token", "")
    channels = config.get("channel_ids") or []
    if isinstance(channels, str):
        channels = [c.strip() for c in channels.split(",") if c.strip()]
    if not token or not channels:
        raise ValueError("Slack requires a Bot Token (Vault secret) and channel_ids.")

    records = []
    failed = 0
    headers = {"Authorization": f"Bearer {token}"}
    with httpx.Client(timeout=20.0, headers=headers) as client:
        for ch in channels:
            try:
                resp = client.get("https://slack.com/api/conversations.history", params={"channel": ch, "limit": 100})
                data = resp.json()
                if not data.get("ok"):
                    failed += 1
                    continue
                body = "\n".join(m.get("text", "") for m in data.get("messages", []) if m.get("text"))
                records.append({"source_name": f"Slack #{ch}", "source_url": None, "text": body})
            except Exception:
                failed += 1

    res = store_text_records(connector_id, "slack", records)
    res["failed"] += failed
    return res


def ingest_jira(connector_id: int, config: dict) -> dict:
    """Sync Jira issues via JQL query."""
    base_url = (config.get("base_url") or "").rstrip("/")
    email = config.get("email", "")
    token = config.get("resolved_secret") or config.get("api_token", "")
    jql = config.get("jql", "ORDER BY updated DESC")
    if not base_url or not email or not token:
        raise ValueError("Jira requires base_url, email, and an API token.")

    with httpx.Client(timeout=20.0, auth=(email, token)) as client:
        resp = client.get(f"{base_url}/rest/api/3/search", params={"jql": jql, "maxResults": 50})
        resp.raise_for_status()
        issues = resp.json().get("issues", [])

    records = []
    for issue in issues:
        fields = issue.get("fields", {})
        key = issue.get("key", "")
        summary = fields.get("summary", "")
        status = (fields.get("status") or {}).get("name", "")
        records.append({
            "source_name": f"{key}: {summary}",
            "source_url": f"{base_url}/browse/{key}",
            "text": f"[{key}] {summary}\nStatus: {status}\nPriority: {(fields.get('priority') or {}).get('name', '')}",
        })
    return store_text_records(connector_id, "jira", records)


def ingest_notion(connector_id: int, config: dict) -> dict:
    """Sync Notion workspace pages via Notion Search API."""
    token = config.get("resolved_secret") or config.get("api_token", "")
    if not token:
        raise ValueError("Notion requires an integration token.")

    headers = {"Authorization": f"Bearer {token}", "Notion-Version": "2022-06-28"}
    with httpx.Client(timeout=20.0, headers=headers) as client:
        resp = client.post("https://api.notion.com/v1/search", json={"page_size": 50})
        resp.raise_for_status()
        results = resp.json().get("results", [])

    records = []
    for item in results:
        title_props = [v for v in item.get("properties", {}).values() if v.get("type") == "title"]
        title = "Untitled Notion Page"
        if title_props and title_props[0].get("title"):
            title = "".join(t.get("plain_text", "") for t in title_props[0]["title"])
        records.append({
            "source_name": title,
            "source_url": item.get("url"),
            "text": f"Notion {item.get('object', 'page')}: {title} (ID: {item.get('id')})",
        })
    return store_text_records(connector_id, "notion", records)


def ingest_sharepoint(connector_id: int, config: dict) -> dict:
    """Sync SharePoint drive files via Microsoft Graph API."""
    token = config.get("resolved_secret") or config.get("access_token", "")
    site_id = config.get("site_id", "")
    if not token or not site_id:
        raise ValueError("SharePoint requires site_id and Microsoft Graph access token.")

    headers = {"Authorization": f"Bearer {token}"}
    with httpx.Client(timeout=20.0, headers=headers) as client:
        resp = client.get(f"https://graph.microsoft.com/v1.0/sites/{site_id}/drive/root/children")
        resp.raise_for_status()
        items = resp.json().get("value", [])

    records = [
        {
            "source_name": item.get("name", "SharePoint Item"),
            "source_url": item.get("webUrl"),
            "text": f"SharePoint file: {item.get('name')} | Size: {item.get('size', 0)} bytes",
        }
        for item in items
    ]
    return store_text_records(connector_id, "sharepoint", records)


def ingest_s3(connector_id: int, config: dict) -> dict:
    """Sync text/markdown/json objects from an S3 bucket."""
    try:
        import boto3
    except ImportError as exc:
        raise RuntimeError("Amazon S3 connector requires 'boto3' installed in backend.") from exc

    bucket = config.get("bucket", "")
    prefix = config.get("prefix", "")
    if not bucket:
        raise ValueError("Amazon S3 requires 'bucket' in config.")

    s3 = boto3.client("s3")
    objs = s3.list_objects_v2(Bucket=bucket, Prefix=prefix, MaxKeys=50).get("Contents", [])
    records = []
    skipped = 0
    for obj in objs:
        key = obj["Key"]
        if not key.lower().endswith((".txt", ".md", ".csv", ".json")):
            skipped += 1
            continue
        body = s3.get_object(Bucket=bucket, Key=key)["Body"].read().decode("utf-8", errors="ignore")
        records.append({"source_name": f"s3://{bucket}/{key}", "source_url": None, "text": body})

    res = store_text_records(connector_id, "s3", records)
    res["skipped"] += skipped
    return res
