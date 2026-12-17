"""
Gmail Connector + 30 Gmail MCP Tools (drafts, messages, threads, labels, filters).
Uses Gmail REST v1 via httpx and OAuth access tokens (stored in SecretVault or connector config).
"""
from typing import Any, Optional
import base64
from email.message import EmailMessage
import httpx
from langchain_core.tools import StructuredTool

GMAIL_API_BASE = "https://gmail.googleapis.com/gmail/v1/users/me"

GMAIL_MCP_TOOLS: list[dict[str, str]] = [
    {"name": "create_draft", "description": "Create a new Gmail draft."},
    {"name": "update_draft", "description": "Update an existing Gmail draft."},
    {"name": "send_message", "description": "Send an email message."},
    {"name": "reply", "description": "Reply to an existing thread."},
    {"name": "forward", "description": "Forward a message to recipients."},
    {"name": "list_drafts", "description": "List saved drafts."},
    {"name": "get_draft", "description": "Fetch a single draft by ID."},
    {"name": "get_thread", "description": "Fetch all messages in a thread."},
    {"name": "get_message", "description": "Fetch a single message by ID."},
    {"name": "search_threads", "description": "Search Gmail threads using Gmail query syntax."},
    {"name": "label_thread", "description": "Add labels to a thread."},
    {"name": "unlabel_thread", "description": "Remove labels from a thread."},
    {"name": "apply_sensitive_thread_label", "description": "Tag a thread with a sensitivity label."},
    {"name": "trash_thread", "description": "Move a thread to Trash."},
    {"name": "untrash_thread", "description": "Restore a thread from Trash."},
    {"name": "mark_thread_spam", "description": "Mark a thread as Spam."},
    {"name": "unmark_thread_spam", "description": "Remove Spam label from a thread."},
    {"name": "list_labels", "description": "List all Gmail labels."},
    {"name": "label_message", "description": "Add labels to a message."},
    {"name": "update_message_labels", "description": "Modify labels on a message."},
    {"name": "unlabel_message", "description": "Remove labels from a message."},
    {"name": "apply_sensitive_message_label", "description": "Tag a message with a sensitivity label."},
    {"name": "trash_message", "description": "Move a message to Trash."},
    {"name": "untrash_message", "description": "Restore a message from Trash."},
    {"name": "mark_message_spam", "description": "Mark a message as Spam."},
    {"name": "unmark_message_spam", "description": "Remove Spam label from a message."},
    {"name": "create_label", "description": "Create a new Gmail label."},
    {"name": "create_filter", "description": "Create a Gmail inbox filter."},
    {"name": "update_label", "description": "Rename or update a Gmail label."},
    {"name": "list_filters", "description": "List configured Gmail filters."},
]

DEFAULT_GMAIL_TOOL_NAMES = [t["name"] for t in GMAIL_MCP_TOOLS]


def _encode_raw_email(to: str, subject: str, body: str, thread_id: Optional[str] = None) -> dict:
    msg = EmailMessage()
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode("utf-8")
    payload: dict[str, Any] = {"raw": raw}
    if thread_id:
        payload["threadId"] = thread_id
    return payload


def execute_gmail_mcp_tool(tool_name: str, access_token: str, params: dict) -> dict:
    """Execute one of the 30 Gmail MCP tools against Gmail REST API v1."""
    if not access_token:
        raise ValueError("Gmail OAuth access token is required (set in Secret Vault or connector config).")

    headers = {"Authorization": f"Bearer {access_token}", "Content-Type": "application/json"}
    with httpx.Client(timeout=20.0, headers=headers) as client:
        if tool_name in ("list_drafts", "list_labels", "list_filters"):
            path = {
                "list_drafts": "/drafts",
                "list_labels": "/labels",
                "list_filters": "/settings/filters",
            }[tool_name]
            r = client.get(f"{GMAIL_API_BASE}{path}")
            r.raise_for_status()
            return r.json()

        if tool_name == "search_threads":
            r = client.get(f"{GMAIL_API_BASE}/threads", params={"q": params.get("query", ""), "maxResults": params.get("max_results", 20)})
            r.raise_for_status()
            return r.json()

        if tool_name in ("get_draft", "get_thread", "get_message"):
            resource = tool_name.split("_", 1)[1] + "s"
            obj_id = params.get("id") or params.get(f"{tool_name.split('_', 1)[1]}_id")
            r = client.get(f"{GMAIL_API_BASE}/{resource}/{obj_id}")
            r.raise_for_status()
            return r.json()

        if tool_name in ("send_message", "reply", "forward"):
            payload = _encode_raw_email(
                to=params["to"],
                subject=params.get("subject", ""),
                body=params.get("body", ""),
                thread_id=params.get("thread_id"),
            )
            r = client.post(f"{GMAIL_API_BASE}/messages/send", json=payload)
            r.raise_for_status()
            return r.json()

        if tool_name == "create_draft":
            payload = {"message": _encode_raw_email(params["to"], params.get("subject", ""), params.get("body", ""))}
            r = client.post(f"{GMAIL_API_BASE}/drafts", json=payload)
            r.raise_for_status()
            return r.json()

        if tool_name == "update_draft":
            payload = {"message": _encode_raw_email(params["to"], params.get("subject", ""), params.get("body", ""))}
            r = client.put(f"{GMAIL_API_BASE}/drafts/{params['draft_id']}", json=payload)
            r.raise_for_status()
            return r.json()

        if tool_name in ("trash_thread", "untrash_thread", "trash_message", "untrash_message"):
            action, target = tool_name.split("_", 1)
            r = client.post(f"{GMAIL_API_BASE}/{target}s/{params['id']}/{action}")
            r.raise_for_status()
            return r.json()

        if tool_name in ("create_label", "update_label"):
            if tool_name == "create_label":
                r = client.post(f"{GMAIL_API_BASE}/labels", json={"name": params["name"]})
            else:
                r = client.patch(f"{GMAIL_API_BASE}/labels/{params['label_id']}", json={"name": params["name"]})
            r.raise_for_status()
            return r.json()

        if tool_name == "create_filter":
            r = client.post(f"{GMAIL_API_BASE}/settings/filters", json=params)
            r.raise_for_status()
            return r.json()

        # Label / spam mutations on threads or messages
        is_thread = "thread" in tool_name
        resource = "threads" if is_thread else "messages"
        target_id = params.get("id") or params.get("thread_id") or params.get("message_id")
        body = {}
        if "unmark" in tool_name and "spam" in tool_name:
            body = {"removeLabelIds": ["SPAM"]}
        elif "mark" in tool_name and "spam" in tool_name:
            body = {"addLabelIds": ["SPAM"]}
        elif "unlabel" in tool_name:
            body = {"removeLabelIds": params.get("label_ids", [])}
        elif "apply_sensitive" in tool_name:
            body = {"addLabelIds": params.get("label_ids", ["SENSITIVE"])}
        else:
            body = {
                "addLabelIds": params.get("add_label_ids", params.get("label_ids", [])),
                "removeLabelIds": params.get("remove_label_ids", []),
            }
        r = client.post(f"{GMAIL_API_BASE}/{resource}/{target_id}/modify", json=body)
        r.raise_for_status()
        return r.json()


def get_gmail_langchain_tools(access_token: str, enabled_tools: list[str]) -> list[StructuredTool]:
    """Build LangChain StructuredTools for the enabled Gmail MCP actions."""
    enabled_set = set(enabled_tools)
    tools: list[StructuredTool] = []
    for meta in GMAIL_MCP_TOOLS:
        name = meta["name"]
        if name not in enabled_set:
            continue

        def _make_fn(action_name: str):
            def _run(**kwargs) -> str:
                return str(execute_gmail_mcp_tool(action_name, access_token, kwargs))
            return _run

        tools.append(
            StructuredTool.from_function(
                func=_make_fn(name),
                name=f"gmail_{name}",
                description=meta["description"],
            )
        )
    return tools


def ingest_gmail(connector_id: int, config: dict) -> dict:
    """Ingest recent Gmail messages into DocumentChunks using OAuth access token."""
    from app.connectors.integrations import store_text_records

    access_token = config.get("resolved_secret") or config.get("access_token", "")
    if not access_token:
        raise ValueError("Missing Gmail OAuth access token (link a Secret Vault token or set access_token).")

    query = config.get("query", "")
    max_results = int(config.get("max_results", 25))
    headers = {"Authorization": f"Bearer {access_token}"}

    records = []
    skipped = 0
    failed = 0
    with httpx.Client(timeout=20.0, headers=headers) as client:
        listing = client.get(f"{GMAIL_API_BASE}/messages", params={"q": query, "maxResults": max_results})
        listing.raise_for_status()
        messages = listing.json().get("messages", [])

        for m in messages:
            try:
                detail = client.get(f"{GMAIL_API_BASE}/messages/{m['id']}", params={"format": "full"})
                detail.raise_for_status()
                payload = detail.json()
                hdrs = {h["name"].lower(): h["value"] for h in payload.get("payload", {}).get("headers", [])}
                snippet = payload.get("snippet", "")
                text = f"Subject: {hdrs.get('subject', '(No Subject)')}\nFrom: {hdrs.get('from', '')}\nDate: {hdrs.get('date', '')}\n\n{snippet}".strip()
                if not snippet:
                    skipped += 1
                    continue
                records.append({
                    "source_name": hdrs.get("subject", f"Gmail/{m['id']}"),
                    "source_url": f"https://mail.google.com/mail/u/0/#inbox/{m['id']}",
                    "text": text,
                    "metadata": {"message_id": m["id"], "thread_id": payload.get("threadId")},
                })
            except Exception:
                failed += 1

    res = store_text_records(connector_id, "gmail", records)
    res["skipped"] += skipped
    res["failed"] += failed
    return res
