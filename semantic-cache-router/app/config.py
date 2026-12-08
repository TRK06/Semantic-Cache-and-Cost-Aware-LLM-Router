from functools import lru_cache
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file='.env', env_file_encoding='utf-8', extra='ignore')
    app_name: str = 'Semantic Cache and Cost-Aware Router'
    environment: str = 'development'
    database_url: str = 'sqlite+aiosqlite:///./semantic_cache.db'
    redis_url: str = 'redis://localhost:6379/0'
    redis_enabled: bool = False
    llm_provider: str = 'mock'
    llm_api_key: str | None = None
    llm_api_base: str = 'https://api.openai.com/v1'
    small_model: str = 'gpt-4o-mini'
    large_model: str = 'gpt-4o'
    embedding_provider: str = Field(default='sentence-transformers', pattern='^(sentence-transformers|hash)$')
    embedding_model: str = 'sentence-transformers/all-MiniLM-L6-v2'
    embedding_dimensions: int = Field(default=384, gt=0)
    semantic_threshold: float = Field(default=0.88, ge=0, le=1)
    semantic_cache_experimental_enabled: bool = False
    semantic_validator_enabled: bool = False
    semantic_validator_model: str = 'cross-encoder/stsb-roberta-base'
    semantic_validator_threshold: float = Field(default=0.80, ge=0, le=1)
    semantic_validator_max_candidates: int = Field(default=5, ge=1, le=20)
    cache_ttl_seconds: int = Field(default=3600, gt=0)
    request_max_chars: int = 12000
    estimated_output_tokens: int = Field(default=350, gt=0)
    llm_temperature: float = Field(default=0.0, ge=0, le=2)
    monthly_budget_usd: float | None = Field(default=100.0, ge=0)
    request_coalesce_timeout_seconds: float = Field(default=60.0, gt=0)
    rate_limit_per_minute: int = 60
    request_timeout_seconds: float = 20.0
    pricing_version: str = '2026-01'
    model_price_aliases: dict[str, str] = Field(default_factory=dict)
    small_input_price_per_million: float = 0.15
    small_output_price_per_million: float = 0.60
    large_input_price_per_million: float = 2.50
    large_output_price_per_million: float = 10.00
    cache_enabled: bool = True
    tenant_header: str = 'X-Tenant-ID'
    conversation_context_messages: int = Field(default=12, ge=0, le=50)
    conversation_context_max_chars: int = Field(default=8000, gt=0, le=100000)

@lru_cache
def get_settings() -> Settings:
    return Settings()
