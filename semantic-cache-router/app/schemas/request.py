from pydantic import BaseModel, Field, ConfigDict

class QueryRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    query: str = Field(min_length=1, max_length=12000)
    metadata: dict[str, str | int | float | bool] = Field(default_factory=dict)
    knowledge_base_version: str = Field(default='default', min_length=1, max_length=128, pattern='^[A-Za-z0-9][A-Za-z0-9_-]*$')
    use_cache: bool = True
    quality: str = Field(default='balanced', pattern='^(economy|balanced|high)$')
    routing_strategy: str = Field(default='rules', pattern='^(rules|scoring)$')
    max_cost_usd: float | None = Field(default=None, gt=0)
    # Internal telemetry field used by the conversation endpoint; never required for plain queries.
    query_preview: str | None = Field(default=None, max_length=500)
    conversation_id: str | None = Field(default=None, max_length=36)

class CacheSearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=12000)
    metadata: dict[str, str | int | float | bool] = Field(default_factory=dict)
    knowledge_base_version: str = Field(default='default', min_length=1, max_length=128, pattern='^[A-Za-z0-9][A-Za-z0-9_-]*$')
    quality: str = Field(default='balanced', pattern='^(economy|balanced|high)$')

class CompareRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    query: str = Field(min_length=1, max_length=12000)
