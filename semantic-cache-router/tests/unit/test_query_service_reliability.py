import asyncio
import pytest
from sqlalchemy import select
from app.config import get_settings
from app.database.connection import session_factory
from app.database.models import RequestEvent
from app.llm.provider import LLMResult, MockProvider
from app.services.query_service import QueryService
from app.schemas.request import QueryRequest
from app.core.exceptions import BudgetExceededError
from app.routing.router import ModelRouter
from app.llm.cost_calculator import CostCalculator

class MeteredProvider:
    def __init__(self): self.calls=0
    async def generate(self,query,model):
        self.calls+=1
        return LLMResult('metered response',model+'-2026-01-01',31,350,4.0,actual_cost_usd=0.0042,
                         requested_model=model,usage_source='provider',provider_model=model+'-2026-01-01')

@pytest.mark.asyncio
async def test_provider_actual_cost_and_estimate_are_recorded_separately():
    cfg=get_settings(); provider=MeteredProvider(); service=QueryService(provider=provider)
    result=await service.run(QueryRequest(query='Account for a dated model alias',use_cache=False),'actual-cost')
    assert result['model']==cfg.small_model+'-2026-01-01'
    assert result['actual_cost_usd']==pytest.approx(0.0042)
    assert result['estimated_cost_usd']>0 and result['estimated_cost_usd']!=result['actual_cost_usd']
    assert result['pricing_version']==cfg.pricing_version and result['usage_source']=='provider'
    assert 'configured_model_date_or_version_suffix' in result['pricing_rule']
    async with session_factory()() as session:
        event=(await session.execute(select(RequestEvent).where(RequestEvent.tenant_id=='actual-cost'))).scalar_one()
    assert event.actual_cost_usd==pytest.approx(0.0042)
    assert event.estimated_cost_usd==pytest.approx(result['estimated_cost_usd'])
    assert event.pricing_version==cfg.pricing_version and event.usage_source=='provider'

@pytest.mark.asyncio
async def test_unknown_returned_model_is_conservatively_estimated_and_not_reconciled_as_zero():
    class UnknownProvider:
        async def generate(self,query,model):
            return LLMResult('answer with an unknown returned model','vendor-opaque-release',30,20,3.0,
                actual_cost_usd=.00031,requested_model=model,usage_source='provider',provider_model='vendor-opaque-release')
    cfg=get_settings(); service=QueryService(provider=UnknownProvider()); tenant='unknown-priced-provider'
    result=await service.run(QueryRequest(query='Record this returned identifier',use_cache=False),tenant)
    expected=CostCalculator().conservative_estimate(30,20)
    assert result['estimated_cost_usd']==pytest.approx(expected) and expected>0
    assert result['actual_cost_usd']==pytest.approx(.00031)
    assert 'conservative_max_configured_rates_unknown_provider_model' in result['pricing_rule']
    async with session_factory()() as session:
        event=(await session.execute(select(RequestEvent).where(RequestEvent.tenant_id==tenant))).scalar_one()
    assert event.model=='vendor-opaque-release'
    assert event.estimated_cost_usd==pytest.approx(expected) and event.actual_cost_usd==pytest.approx(.00031)
    assert 'conservative_max_configured_rates_unknown_provider_model' in event.pricing_rule

@pytest.mark.asyncio
async def test_concurrent_queries_atomically_share_monthly_allowance(monkeypatch):
    cfg=get_settings(); query='Compare and evaluate these architecture alternatives and explain the tradeoffs.'
    # The budget holds worst-configured pricing until the provider-reported
    # model is known. Reconciliation then releases unused capacity.
    decision=ModelRouter().choose(query)
    reservation=CostCalculator().conservative_estimate(decision.estimated_input_tokens,decision.estimated_output_tokens)
    monkeypatch.setattr(cfg,'monthly_budget_usd',reservation*1.25)
    provider=MeteredProvider(); service=QueryService(provider=provider)
    request=QueryRequest(query=query,use_cache=False)
    outcomes=await asyncio.gather(*(service.run(request,'query-budget-race') for _ in range(12)),return_exceptions=True)
    successes=[item for item in outcomes if isinstance(item,dict)]
    rejected=[item for item in outcomes if isinstance(item,BudgetExceededError)]
    assert len(successes)>=1 and len(rejected)>=1
    assert provider.calls==len(successes)
    async with session_factory()() as session:
        events=(await session.execute(select(RequestEvent).where(RequestEvent.tenant_id=='query-budget-race',RequestEvent.status=='success'))).scalars().all()
    assert sum(event.estimated_cost_usd for event in events)<=cfg.monthly_budget_usd+1e-12
