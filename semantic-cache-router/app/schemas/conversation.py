from pydantic import BaseModel, Field, ConfigDict

class ConversationCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    title: str | None = Field(default=None, max_length=200)

class ConversationRename(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    title: str = Field(min_length=1, max_length=200)

class ChatMessageRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    query: str = Field(min_length=1, max_length=12000)
    quality: str = Field(default='balanced', pattern='^(economy|balanced|high)$')
    routing_strategy: str = Field(default='rules', pattern='^(rules|scoring)$')
    use_cache: bool = True
    max_cost_usd: float | None = Field(default=None, gt=0)
    knowledge_base_version: str = Field(default='default', min_length=1, max_length=128, pattern='^[A-Za-z0-9][A-Za-z0-9_-]*$')

class BudgetConfigUpdate(BaseModel):
    budget_enabled: bool = True
    monthly_budget_usd: float | None = Field(default=None, ge=0)
    max_cost_usd_per_request: float | None = Field(default=None, gt=0)
