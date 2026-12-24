from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Campus Assistant API"
    environment: str = "development"
    secret_key: str = "change-me-before-deploying-please-32chars"
    access_token_minutes: int = 20
    refresh_token_days: int = 14
    database_url: str = "postgresql+asyncpg://campus:campus@localhost:5432/campus"
    sync_database_url: str = "postgresql+psycopg://campus:campus@localhost:5432/campus"
    redis_url: str = "redis://localhost:6379/0"
    qdrant_url: str = "http://localhost:6333"
    qdrant_api_key: str | None = None
    qdrant_collection: str = "campus_documents"
    upload_dir: str = "/data/uploads"
    max_upload_bytes: int = 20 * 1024 * 1024
    allowed_origins: str = "http://localhost:5173,http://localhost:8080"
    llm_base_url: str | None = None
    llm_api_key: str | None = None
    llm_model: str = "yandexgpt"
    llm_trace_enabled: bool = False
    embedding_model: str = "BAAI/bge-m3"
    reranker_model: str = "BAAI/bge-reranker-v2-m3"
    rag_candidate_limit: int = 20
    rag_result_limit: int = 5
    rag_min_score: float = 0.25
    rag_chunk_size: int = 1800
    rag_chunk_overlap: int = 200
    langfuse_public_key: str | None = None
    langfuse_secret_key: str | None = None
    langfuse_host: str | None = None
    seed_admin_email: str = "admin@campus.local"
    seed_admin_username: str = "admin"
    seed_admin_password: str = ""
    seed_student_email: str = "student@campus.local"
    seed_student_username: str = "student"
    seed_student_password: str = ""
    llm_price_prompt_per_1k: float = 0.0
    llm_price_completion_per_1k: float = 0.0
    llm_cost_currency: str = "RUB"

    @property
    def cors_origins(self) -> list[str]:
        return [origin.strip() for origin in self.allowed_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
