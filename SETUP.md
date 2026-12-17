# Nexus — Quick Start

## Prerequisites
- Docker + Docker Compose
- Anthropic API key (or OpenAI / Ollama)
- Tavily API key (for web search agent)

## 1. Configure environment
```bash
cp backend/.env.example backend/.env
# Edit backend/.env — set your API keys
```

## 2. Start all services
```bash
docker-compose up --build
```

Services:
- Backend API: http://localhost:8002
- Frontend UI: http://localhost:3002
- API Docs: http://localhost:8002/docs
- PostgreSQL: localhost:5432
- Redis: localhost:6380

## 3. Create first admin user
```bash
curl -X POST http://localhost:8002/api/v1/auth/register \
  -H "Content-Type: application/json" \
  -d '{"email":"admin@nexus.ai","full_name":"Admin","password":"admin123","role":"admin"}'
```

## 4. Add a connector (Google Drive example)
```bash
# First login to get token
TOKEN=$(curl -s -X POST http://localhost:8002/api/v1/auth/login \
  -d "username=admin@nexus.ai&password=admin123" | jq -r .access_token)

# Create connector
curl -X POST http://localhost:8002/api/v1/connectors/ \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "name": "Company Docs",
    "source_type": "gdrive",
    "config": {"folder_id": "YOUR_GDRIVE_FOLDER_ID"},
    "allowed_roles": ["admin", "analyst"],
    "schedule": "0 2 * * *"
  }'
```

## 5. Ask a question
Open http://localhost:3002, login, and start asking.

---

## Project Structure
```
nexus/
├── backend/
│   ├── app/
│   │   ├── agents/
│   │   │   ├── state.py          # LangGraph shared state
│   │   │   ├── orchestrator.py   # Main graph + router
│   │   │   ├── internal_agent.py # RAG agent (pgvector)
│   │   │   ├── web_agent.py      # Tavily search agent
│   │   │   └── llm_factory.py    # LLM provider switcher
│   │   ├── api/routes/
│   │   │   ├── auth.py           # Login / register
│   │   │   ├── query.py          # /query endpoint
│   │   │   ├── connectors.py     # Connector CRUD + sync
│   │   │   └── audit.py          # Audit logs + scheduler
│   │   ├── connectors/
│   │   │   ├── gdrive.py         # Google Drive ingestion
│   │   │   └── postgres_connector.py  # NL→SQL structured queries
│   │   ├── models/               # SQLAlchemy models
│   │   ├── services/
│   │   │   ├── guardrails.py     # Keyword/pattern blocking
│   │   │   ├── pii_masking.py    # Presidio PII masking
│   │   │   ├── scheduler.py      # APScheduler cron jobs
│   │   │   └── notifications.py  # Slack + email
│   │   ├── core/
│   │   │   ├── config.py         # All settings via .env
│   │   │   ├── database.py       # SQLAlchemy + pgvector init
│   │   │   └── security.py       # JWT + RBAC
│   │   └── main.py               # FastAPI app entrypoint
│   ├── requirements.txt
│   └── Dockerfile
├── frontend/
│   └── src/
│       ├── pages/
│       │   ├── Chat.jsx          # Main chat UI with citations
│       │   ├── Connectors.jsx    # Connector management
│       │   ├── AuditLog.jsx      # Admin audit view
│       │   └── Login.jsx
│       ├── components/
│       │   ├── SourceCard.jsx    # Citation card
│       │   └── ReasoningTrace.jsx # Collapsible trace
│       ├── api/client.js         # Axios + auth interceptors
│       └── App.jsx               # Router + layout
└── docker-compose.yml
```

## 5. Add Salesforce connector
```bash
curl -X POST http://localhost:8002/api/v1/connectors/ \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "name": "Salesforce CRM",
    "source_type": "salesforce",
    "config": {
      "auth_method": "password",
      "username": "your@salesforce.com",
      "password": "your_password",
      "security_token": "your_token",
      "domain": "login",
      "objects": ["Account", "Opportunity", "Case"]
    },
    "allowed_roles": ["admin", "analyst"],
    "schedule": "0 1 * * *"
  }'
```

---

## Extend — Adding a new connector
1. Create `backend/app/connectors/<name>.py` with an `ingest_<name>()` function
2. Add ingestion call in `connectors.py` route based on `source_type`
3. Add source type icon in `frontend/src/pages/Connectors.jsx`

## Extend — Adding a new agent
1. Add a new async node function in `backend/app/agents/`
2. Register it as a node in `orchestrator.py` StateGraph
3. Add a routing condition in `decide_route()`
