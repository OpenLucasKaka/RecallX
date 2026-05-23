from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "RecallX"
    app_env: str = "dev"

    embedding_provider: str = "dummy"
    embedding_api_url: str = ""
    embedding_api_key: str = ""
    embedding_model: str = "text-embedding-3-small"
    api_http_client: str = "httpx"
    embedding_tls_verify: bool = True

    llm_api_url: str = ""
    llm_api_key: str = ""
    llm_model: str = "qwen-plus"
    llm_tls_verify: bool = True

    vector_store_provider: str = "qdrant"
    qdrant_url: str = ""
    qdrant_path: str = ".qdrant"
    qdrant_collection: str = "rag_chunks"
    vector_size: int = 0

    chunk_size: int = 500
    chunk_overlap: int = 80
    semantic_chunking_enabled: bool = False
    semantic_breakpoint_percentile: int = 92
    semantic_min_chunk_tokens: int = 80
    semantic_max_chunk_tokens: int = 280
    semantic_buffer_size: int = 1
    retrieval_top_k: int = 5


settings = Settings()
