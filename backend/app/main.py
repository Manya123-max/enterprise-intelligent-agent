from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
from app.core.config import settings
from app.core.database import init_db
from app.services.scheduler import start_scheduler, stop_scheduler
from app.api.routes import (
    auth,
    query,
    connectors,
    audit,
    upload,
    vault,
    llm_endpoints,
    guardrails,
    collections,
    overview,
    agents,
    chats,
    demo,
)
import logging

logging.basicConfig(level=logging.INFO)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    init_db()
    start_scheduler()
    yield
    # Shutdown
    stop_scheduler()


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.VERSION,
    description="Enterprise Intelligent Agent Platform",
    lifespan=lifespan,
)

cors_origins = [o.strip() for o in settings.CORS_ORIGINS.split(",") if o.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_origin_regex=r"https://.*\.netlify\.app",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Register routes
app.include_router(auth.router, prefix="/api/v1")
app.include_router(query.router, prefix="/api/v1")
app.include_router(connectors.router, prefix="/api/v1")
app.include_router(audit.router, prefix="/api/v1")
app.include_router(upload.router, prefix="/api/v1")
app.include_router(vault.router, prefix="/api/v1")
app.include_router(llm_endpoints.router, prefix="/api/v1")
app.include_router(guardrails.router, prefix="/api/v1")
app.include_router(collections.router, prefix="/api/v1")
app.include_router(overview.router, prefix="/api/v1")
app.include_router(agents.router, prefix="/api/v1")
app.include_router(chats.router, prefix="/api/v1")
app.include_router(demo.router, prefix="/api/v1")


@app.api_route("/", methods=["GET", "HEAD"])
@app.api_route("/health", methods=["GET", "HEAD"])
def health():
    return {"status": "ok", "app": settings.APP_NAME, "version": settings.VERSION}
