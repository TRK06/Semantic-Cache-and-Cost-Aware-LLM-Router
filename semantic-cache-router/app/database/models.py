from datetime import datetime, timezone
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy import String, Float, Integer, Boolean, DateTime, Text, JSON, CheckConstraint, ForeignKey

class Base(DeclarativeBase): pass

class RequestEvent(Base):
    __tablename__='request_events'
    id: Mapped[str]=mapped_column(String(36), primary_key=True)
    tenant_id: Mapped[str]=mapped_column(String(128), index=True)
    timestamp: Mapped[datetime]=mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), index=True)
    model: Mapped[str|None]=mapped_column(String(128), nullable=True)
    provider: Mapped[str|None]=mapped_column(String(64), nullable=True, index=True)
    query_preview: Mapped[str|None]=mapped_column(String(500), nullable=True)
    input_tokens: Mapped[int]=mapped_column(Integer, default=0)
    output_tokens: Mapped[int]=mapped_column(Integer, default=0)
    estimated_cost_usd: Mapped[float]=mapped_column(Float, default=0)
    estimated_savings_usd: Mapped[float]=mapped_column(Float, default=0)
    actual_cost_usd: Mapped[float|None]=mapped_column(Float, nullable=True)
    pricing_version: Mapped[str|None]=mapped_column(String(64), nullable=True)
    pricing_rule: Mapped[str|None]=mapped_column(String(96), nullable=True)
    usage_source: Mapped[str|None]=mapped_column(String(32), nullable=True)
    cache_hit: Mapped[bool]=mapped_column(Boolean, default=False)
    cache_type: Mapped[str|None]=mapped_column(String(32), nullable=True)
    cache_entry_id: Mapped[str|None]=mapped_column(String(64), nullable=True)
    similarity: Mapped[float|None]=mapped_column(Float, nullable=True)
    semantic_validation_score: Mapped[float|None]=mapped_column(Float, nullable=True)
    conversation_id: Mapped[str|None]=mapped_column(String(36), nullable=True, index=True)
    embedding_ms: Mapped[float]=mapped_column(Float, default=0)
    cache_lookup_ms: Mapped[float]=mapped_column(Float, default=0)
    llm_ms: Mapped[float]=mapped_column(Float, default=0)
    total_ms: Mapped[float]=mapped_column(Float, default=0)
    routing: Mapped[dict]=mapped_column(JSON, default=dict)
    status: Mapped[str]=mapped_column(String(32), default='success')
    error: Mapped[str|None]=mapped_column(Text, nullable=True)

class Conversation(Base):
    __tablename__='conversations'
    id: Mapped[str]=mapped_column(String(36), primary_key=True)
    tenant_id: Mapped[str]=mapped_column(String(128), index=True)
    title: Mapped[str]=mapped_column(String(200), nullable=False, default='New chat')
    preview: Mapped[str|None]=mapped_column(String(500), nullable=True)
    message_count: Mapped[int]=mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), index=True)
    updated_at: Mapped[datetime]=mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), index=True)

class ConversationMessage(Base):
    __tablename__='conversation_messages'
    id: Mapped[str]=mapped_column(String(36), primary_key=True)
    conversation_id: Mapped[str]=mapped_column(String(36), ForeignKey('conversations.id', ondelete='CASCADE'), index=True)
    tenant_id: Mapped[str]=mapped_column(String(128), index=True)
    role: Mapped[str]=mapped_column(String(16), nullable=False)
    content: Mapped[str]=mapped_column(Text, nullable=False, default='')
    request_id: Mapped[str|None]=mapped_column(String(36), nullable=True, index=True)
    execution: Mapped[dict]=mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), index=True)

class TenantBudgetConfig(Base):
    __tablename__='tenant_budget_configs'
    tenant_id: Mapped[str]=mapped_column(String(128), primary_key=True)
    budget_enabled: Mapped[bool]=mapped_column(Boolean, nullable=False, default=True)
    monthly_budget_usd: Mapped[float|None]=mapped_column(Float, nullable=True)
    max_cost_usd_per_request: Mapped[float|None]=mapped_column(Float, nullable=True)
    updated_at: Mapped[datetime]=mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

class TenantBudgetAccount(Base):
    __tablename__='tenant_budget_accounts'
    __table_args__=(CheckConstraint('spent_usd >= 0',name='ck_budget_account_spent_nonnegative'),
                    CheckConstraint('reserved_usd >= 0',name='ck_budget_account_reserved_nonnegative'))
    tenant_id: Mapped[str]=mapped_column(String(128), primary_key=True)
    period: Mapped[str]=mapped_column(String(7), primary_key=True)
    spent_usd: Mapped[float]=mapped_column(Float, nullable=False, default=0.0)
    reserved_usd: Mapped[float]=mapped_column(Float, nullable=False, default=0.0)
    updated_at: Mapped[datetime]=mapped_column(DateTime(timezone=True), default=lambda:datetime.now(timezone.utc), onupdate=lambda:datetime.now(timezone.utc))

class BudgetReservation(Base):
    __tablename__='budget_reservations'
    __table_args__=(CheckConstraint('reserved_usd >= 0',name='ck_budget_reservation_amount_nonnegative'),
                    CheckConstraint('final_estimated_cost_usd IS NULL OR final_estimated_cost_usd >= 0',name='ck_budget_reservation_final_nonnegative'),
                    CheckConstraint("status IN ('reserved','reconciled','expired')",name='ck_budget_reservation_status'))
    id: Mapped[str]=mapped_column(String(36), primary_key=True)
    tenant_id: Mapped[str]=mapped_column(String(128), nullable=False, index=True)
    period: Mapped[str]=mapped_column(String(7), nullable=False, index=True)
    reserved_usd: Mapped[float]=mapped_column(Float, nullable=False)
    final_estimated_cost_usd: Mapped[float|None]=mapped_column(Float, nullable=True)
    status: Mapped[str]=mapped_column(String(16), nullable=False, default='reserved', index=True)
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True), default=lambda:datetime.now(timezone.utc))
    reconciled_at: Mapped[datetime|None]=mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[datetime|None]=mapped_column(DateTime(timezone=True), nullable=True, index=True)
