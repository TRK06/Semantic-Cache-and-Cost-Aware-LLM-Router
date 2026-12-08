import asyncio
import pytest
from app.cache.semantic_cache import SemanticCache
from app.core.exceptions import CoalescingTimeoutError
from app.llm.provider import LLMResult, MockProvider
from app.services.query_service import QueryService
from app.schemas.request import QueryRequest

class CountingSlowProvider:
    def __init__(self, gate=None): self.calls=0; self.gate=gate
    async def generate(self,query,model):
        self.calls+=1
        if self.gate: await self.gate.wait()
        else: await asyncio.sleep(0.04)
        answer=f'coalesced answer for {query}'
        return LLMResult(answer,model,5,8,40,requested_model=model,usage_source='estimated')

@pytest.mark.asyncio
async def test_identical_concurrent_eligible_misses_generate_once_and_followers_hit():
    cache=SemanticCache(); provider=CountingSlowProvider(); service=QueryService(cache=cache,provider=provider)
    request=QueryRequest(query='An identical safe cache miss?')
    results=await asyncio.gather(*(service.run(request,'coalesce-tenant') for _ in range(16)))
    assert provider.calls==1
    assert sum(not result['cache_hit'] for result in results)==1
    assert sum(result['cache_hit'] for result in results)==15
    assert len({result['answer'] for result in results})==1

@pytest.mark.asyncio
async def test_different_metadata_does_not_coalesce_and_keeps_cache_dimensions():
    provider=CountingSlowProvider(); service=QueryService(cache=SemanticCache(),provider=provider)
    a=QueryRequest(query='What is the cache context?',metadata={'document':'A'})
    b=QueryRequest(query='What is the cache context?',metadata={'document':'B'})
    results=await asyncio.gather(service.run(a,'coalesce-metadata'),service.run(b,'coalesce-metadata'))
    assert provider.calls==2 and all(not result['cache_hit'] for result in results)

@pytest.mark.asyncio
async def test_waiter_times_out_without_starting_duplicate_generation(monkeypatch):
    from app.config import get_settings
    cfg=get_settings(); monkeypatch.setattr(cfg,'request_coalesce_timeout_seconds',0.01)
    gate=asyncio.Event(); provider=CountingSlowProvider(gate); service=QueryService(cache=SemanticCache(),provider=provider)
    request=QueryRequest(query='Timeout coalescing safe query?')
    leader=asyncio.create_task(service.run(request,'coalesce-timeout'))
    for _ in range(100):
        if provider.calls: break
        await asyncio.sleep(0.005)
    assert provider.calls==1
    with pytest.raises(CoalescingTimeoutError): await service.run(request,'coalesce-timeout')
    gate.set(); result=await leader
    assert result['status']=='success' and provider.calls==1
