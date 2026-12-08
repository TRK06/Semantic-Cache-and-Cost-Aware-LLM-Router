import asyncio, time
import pytest
from app.cache.semantic_cache import SemanticCache

@pytest.mark.asyncio
async def test_exact_match_hit():
 c=SemanticCache(); await c.store('How does semantic caching work?','answer','mini','t1')
 hit=await c.lookup('how does semantic caching work?','t1'); assert hit and hit['cache_type']=='exact'
@pytest.mark.asyncio
async def test_semantic_hit_for_punctuation_paraphrase_requires_opt_in(monkeypatch):
 import app.cache.semantic_cache as semantic_module
 cfg=semantic_module.get_settings().model_copy(update={'semantic_cache_experimental_enabled':True})
 monkeypatch.setattr(semantic_module,'get_settings',lambda:cfg)
 c=SemanticCache(); await c.store('What is a semantic cache?','answer','mini','t1')
 hit=await c.lookup('What is a semantic cache!','t1',threshold=.99); assert hit and hit['cache_type']=='semantic'

@pytest.mark.asyncio
async def test_default_policy_is_exact_only_and_normalized_exact_still_hits():
 c=SemanticCache(); await c.store('  What is a semantic cache?  ','answer','mini','exact-default')
 assert await c.lookup('What is a semantic cache!','exact-default') is None
 exact=await c.lookup('what is a semantic cache?','exact-default')
 assert exact and exact['cache_type']=='exact'
 assert c.policy_status()['mode']=='exact_only'

@pytest.mark.asyncio
async def test_exact_cache_remains_available_without_embedding_backend():
 class Unavailable:
  available=False; backend='unavailable'; error='model unavailable'; dimensions=384
 c=SemanticCache(embeddings=Unavailable())
 await c.store('exact-only offline query','stored answer','gpt-4o-mini','offline-exact')
 exact=await c.lookup('Exact-only offline query','offline-exact')
 assert exact and exact['cache_type']=='exact'
 assert await c.lookup('similar but not identical offline query','offline-exact') is None
 matches=await c.search('exact-only offline query','offline-exact')
 assert len(matches)==1 and matches[0]['cache_type']=='exact'
@pytest.mark.asyncio
async def test_semantic_miss_and_wrong_match_rejection():
 c=SemanticCache(); await c.store('What is a semantic cache?','answer','mini','t1')
 hit=await c.lookup('How do I bake sourdough bread?', 't1',threshold=.99); assert hit is None
@pytest.mark.asyncio
async def test_expired_entry_is_ignored():
 c=SemanticCache(); entry=await c.store('one two three','answer','mini','t1'); entry.expires_at=time.time()-1
 assert await c.lookup('one two three','t1') is None
@pytest.mark.asyncio
async def test_invalidation_and_tenant_guard():
 c=SemanticCache(); entry=await c.store('question','answer','mini','t1')
 assert not await c.invalidate(entry.id,'t2'); assert await c.invalidate(entry.id,'t1'); assert await c.lookup('question','t1') is None
@pytest.mark.asyncio
async def test_metadata_version_and_tenant_isolation():
 c=SemanticCache(); await c.store('What is cache?','A','m','tenant-a','v1',{'kb':'a'})
 assert await c.lookup('What is cache?','tenant-b','v1',{'kb':'a'}) is None
 assert await c.lookup('What is cache?','tenant-a','v2',{'kb':'a'}) is None
 assert await c.lookup('What is cache?','tenant-a','v1',{'kb':'b'}) is None
 assert (await c.lookup('What is cache?','tenant-a','v1',{'kb':'a'}))['entry'].response=='A'
@pytest.mark.asyncio
async def test_sensitive_and_contextual_queries_not_cached():
 c=SemanticCache(); assert await c.store('My password is swordfish','secret','m','t1') is None
 assert await c.store('Based on the previous message, update my code','private','m','t1') is None
@pytest.mark.asyncio
async def test_cache_statistics_are_tenant_scoped():
 c=SemanticCache(); await c.lookup('miss','a'); await c.lookup('miss','b'); await c.lookup('miss','a')
 assert (await c.stats('a'))['misses']==2; assert (await c.stats('b'))['misses']==1

@pytest.mark.asyncio
async def test_redis_unavailable_falls_back_to_memory(monkeypatch):
 from types import SimpleNamespace
 import app.cache.redis_client as redis_module
 c=SemanticCache()
 cfg=SimpleNamespace(redis_enabled=True,cache_enabled=True,cache_ttl_seconds=3600,semantic_threshold=.88,llm_provider='mock',estimated_output_tokens=350,llm_temperature=0.0,small_model='gpt-4o-mini',large_model='gpt-4o')
 monkeypatch.setattr('app.cache.semantic_cache.get_settings',lambda:cfg)
 class BrokenStore:
  async def connect(self): raise ConnectionError('redis down')
 monkeypatch.setattr(redis_module,'RedisVectorStore',BrokenStore)
 await c.connect(); assert not c.redis_ok
 await c.store('safe question','safe answer','mini','offline')
 assert (await c.lookup('safe question','offline'))['entry'].response=='safe answer'
 stats=await c.stats('offline')
 assert stats['statistics_scope']=='process_local_fallback' and stats['global_complete'] is False

@pytest.mark.asyncio
async def test_metadata_dimensions_must_match_exactly():
 c=SemanticCache()
 await c.store('context question one','answer one','mini','strict-meta','v1',{'account':'a','region':'west'})
 await c.store('context question two','answer two','mini','strict-meta','v1',{'account':'a'})
 assert await c.lookup('context question one','strict-meta','v1',{}) is None
 assert await c.lookup('context question one','strict-meta','v1',{'account':'a'}) is None
 assert await c.lookup('context question two','strict-meta','v1',{'account':'a','region':'west'}) is None
 assert (await c.lookup('context question two','strict-meta','v1',{'account':'a'}))['entry'].response=='answer two'

@pytest.mark.asyncio
async def test_economy_entry_cannot_satisfy_high_quality_request():
 c=SemanticCache(); await c.store('quality policy question','economy answer','gpt-4o-mini','quality-test',quality='economy')
 assert await c.lookup('quality policy question','quality-test',quality='high') is None

@pytest.mark.asyncio
async def test_high_quality_entry_can_satisfy_economy_request():
 c=SemanticCache(); await c.store('quality policy question','high answer','gpt-4o','quality-test',quality='high')
 hit=await c.lookup('quality policy question','quality-test',quality='economy')
 assert hit and hit['entry'].response=='high answer'

@pytest.mark.asyncio
async def test_cache_requires_compatible_provider_and_generation_config():
 from app.cache.semantic_cache import default_generation_config
 c=SemanticCache(); cfg=default_generation_config()
 await c.store('provider policy question','answer','gpt-4o-mini','provider-test',quality='balanced',provider='openai',generation_config=cfg)
 assert await c.lookup('provider policy question','provider-test',quality='balanced',provider='mock',generation_config=cfg) is None
 changed={**cfg,'temperature':0.7}
 assert await c.lookup('provider policy question','provider-test',quality='balanced',provider='openai',generation_config=changed) is None
 assert await c.lookup('provider policy question','provider-test',quality='balanced',provider='openai',generation_config=cfg)

class SharedRedisStats:
 def __init__(self): self.counters={}; self.entries={}
 async def record_event(self,tenant,event):
  c=self.counters.setdefault(tenant,{'hits':0,'misses':0,'exact_hits':0,'semantic_hits':0})
  if event=='miss': c['misses']+=1
  elif event in {'exact','semantic'}:
   c['hits']+=1; c['exact_hits' if event=='exact' else 'semantic_hits']+=1
  else: c[event]=c.get(event,0)+1
 async def put(self,item,ttl): self.entries[item['id']]=dict(item)
 async def get_exact(self,key): return [e for e in self.entries.values() if e.get('exact_key')==key]
 async def search(self,*args,**kwargs): return []
 async def stats(self,tenant):
  from time import time
  c=self.counters.get(tenant,{})
  live=sum(1 for e in self.entries.values() if e.get('tenant')==tenant and e.get('expires_at',0)>time())
  values={k:c.get(k,0) for k in ('hits','misses','exact_hits','semantic_hits','intent_rejected','validator_rejected','validator_errors','semantic_disabled')}; n=values['hits']+values['misses']
  return {**values,'entries':live,'hit_rate':values['hits']/n if n else 0}
 async def delete(self,cache_id): self.entries.pop(cache_id,None)
 async def get(self,cache_id): return self.entries.get(cache_id)

@pytest.mark.asyncio
async def test_redis_stats_are_shared_across_cache_instances_and_expiry():
 shared=SharedRedisStats(); first=SemanticCache(); second=SemanticCache()
 for cache in (first,second): cache.redis=shared; cache.redis_ok=True; cache.redis_state='connected'
 entry=await first.store('persistent cache item','answer','mini','redis-shared')
 await first.lookup('first distributed miss','redis-shared')
 await second.lookup('second distributed miss','redis-shared')
 stats=await second.stats('redis-shared')
 assert stats['statistics_scope']=='redis_distributed' and stats['global_complete']
 assert stats['misses']==2 and stats['entries']==1
 shared.entries[entry.id]['expires_at']=time.time()-1
 assert (await second.stats('redis-shared'))['entries']==0

@pytest.mark.asyncio
async def test_redis_exact_match_is_separate_from_semantic_validator():
 shared=SharedRedisStats(); first=SemanticCache(); second=SemanticCache()
 for cache in (first,second): cache.redis=shared; cache.redis_ok=True; cache.redis_state='connected'
 await first.store('Cache my notification preferences','exact answer','gpt-4o-mini','redis-exact')
 hit=await second.lookup('cache my notification preferences','redis-exact')
 assert hit and hit['cache_type']=='exact' and hit['entry'].response=='exact answer'
