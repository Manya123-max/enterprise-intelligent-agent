from pydantic_settings import BaseSettings
from typing import Optional


class Settings(BaseSettings):
    # App
    APP_NAME: str = "Enterprise Intelligent Agent"
    VERSION: str = "0.1.0"
    DEBUG: bool = False
    CORS_ORIGINS: str = "http://localhost:3002,http://localhost:5173,https://peaceful-paletas-36631f.netlify.app"

    # Security
    SECRET_KEY: str = "your-secret-key-change-in-production"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 8  # 8 hours

    # Database
    DATABASE_URL: str = "postgresql://nexus:nexus@localhost:5432/nexus"
    VECTOR_DB_URL: str = "postgresql://nexus:nexus@localhost:5432/nexus"  # pgvector same DB

    # LLM (switchable)
    LLM_PROVIDER: str = "anthropic"  # "anthropic" | "openai" | "ollama"
    ANTHROPIC_API_KEY: Optional[str] = None
    OPENAI_API_KEY: Optional[str] = None
    OLLAMA_BASE_URL: str = "http://localhost:11434"
    LLM_MODEL: str = "claude-sonnet-4-6"

    # Embeddings
    EMBEDDING_MODEL: str = "sentence-transformers/all-MiniLM-L6-v2"

    # Web Search
    TAVILY_API_KEY: Optional[str] = None

    # Google Drive
    GOOGLE_CREDENTIALS_PATH: Optional[str] = None

    # Notifications
    SLACK_WEBHOOK_URL: Optional[str] = None
    SMTP_HOST: Optional[str] = None
    SMTP_PORT: int = 587
    SMTP_USER: Optional[str] = None
    SMTP_PASSWORD: Optional[str] = None

    # Cache
    REDIS_URL: str = "redis://localhost:6379"

    # PII
    PII_MASKING_ENABLED: bool = True

    class Config:
        env_file = ".env"
        case_sensitive = True


settings = Settings()
