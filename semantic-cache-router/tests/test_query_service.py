import asyncio
import pytest
from app.services.query_service import QueryService
from app.cache.semantic_cache import SemanticCache
from app.llm.provider import MockProvider
from app.schemas.request import QueryRequest

class FailOnce:
 def __init__(self): self.n=0
 async def generate(self,query,model):
  self.n+=1
  if self.n==1: raise TimeoutError('simulated timeout')
  return await MockProvider().generate(query,model)

@pytest.mark.asyncio
async def test_query_runs_and_then_hits_cache():
 s=QueryService(cache=SemanticCache()); req=QueryRequest(query='What is a semantic cache?')
 first=await s.run(req,'test-service'); second=await s.run(req,'test-service')
 assert first['status']=='success' and not first['cache_hit']
 assert second['cache_hit'] and second['estimated_cost_usd']==0
@pytest.mark.asyncio
async def test_provider_timeout_uses_bounded_fallback():
 provider=FailOnce(); s=QueryService(cache=SemanticCache(),provider=provider)
 result=await s.run(QueryRequest(query='simple request',use_cache=False),'fallback-test')
 assert provider.n==2 and result['status']=='success' and 'Fallback' in result['routing']['reason']
@pytest.mark.asyncio
async def test_concurrent_requests_complete_without_corruption():
 s=QueryService(cache=SemanticCache()); req=QueryRequest(query='concurrent question',use_cache=False)
 results=await asyncio.gather(*(s.run(req,'concurrent-test') for _ in range(12)))
 assert len(results)==12 and all(x['status']=='success' for x in results)

from app.llm.provider import LLMResult
class EmptyThenAnswer:
 def __init__(self): self.n=0
 async def generate(self,query,model):
  self.n+=1
  if self.n==1: return LLMResult('',model,1,0,1)
  return await MockProvider().generate(query,model)
@pytest.mark.asyncio
async def test_empty_answer_triggers_one_fallback():
 provider=EmptyThenAnswer(); service=QueryService(cache=SemanticCache(),provider=provider)
 result=await service.run(QueryRequest(query='A request',use_cache=False),'empty-fallback')
 assert provider.n==2 and result['status']=='success' and 'Fallback' in result['routing']['reason']

@pytest.mark.asyncio
async def test_economy_answer_is_not_reused_for_high_quality_request():
 from app.config import get_settings
 cache=SemanticCache(); service=QueryService(cache=cache)
 query='What is a semantic cache?'
 economy=await service.run(QueryRequest(query=query,quality='economy'),'quality-order-economy-high')
 high=await service.run(QueryRequest(query=query,quality='high'),'quality-order-economy-high')
 assert economy['model']==get_settings().small_model and not high['cache_hit']
 assert high['model']==get_settings().large_model

@pytest.mark.asyncio
async def test_high_quality_answer_can_be_reused_for_economy_request():
 cache=SemanticCache(); service=QueryService(cache=cache); query='What is a semantic cache?'
 high=await service.run(QueryRequest(query=query,quality='high'),'quality-order-high-economy')
 economy=await service.run(QueryRequest(query=query,quality='economy'),'quality-order-high-economy')
 assert high['model']!='' and economy['cache_hit'] and economy['answer']==high['answer']

@pytest.mark.asyncio
async def test_small_model_entry_never_satisfies_high_quality_even_if_mislabeled():
 from app.config import get_settings
 cache=SemanticCache(); service=QueryService(cache=cache)
 query='Does model capability tier matter for cache reuse?'
 await cache.store(query,'low capability answer',get_settings().small_model,'small-tier-high',quality='high')
 high=await service.run(QueryRequest(query=query,quality='high'),'small-tier-high')
 assert not high['cache_hit'] and high['model']==get_settings().large_model

@pytest.mark.asyncio
async def test_compatible_quality_provider_and_generation_settings_are_reused():
 cache=SemanticCache(); service=QueryService(cache=cache); req=QueryRequest(query='Compatible generation policy question',quality='balanced')
 first=await service.run(req,'compatible-cache'); second=await service.run(req,'compatible-cache')
 assert not first['cache_hit'] and second['cache_hit']

@pytest.mark.asyncio
async def test_monthly_budget_read_failure_fails_closed(monkeypatch):
 from types import SimpleNamespace
 import app.services.query_service as module
 service=QueryService()
 monkeypatch.setattr(module,'get_settings',lambda:SimpleNamespace(monthly_budget_usd=10.0))
 async def broken_read(*args,**kwargs): raise RuntimeError('database unavailable')
 monkeypatch.setattr(service.budgets,'available',broken_read)
 assert await service._available_monthly_budget('fail-closed-budget')==0.0
