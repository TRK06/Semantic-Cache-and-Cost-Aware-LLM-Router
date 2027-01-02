import asyncio, os, time, uuid
import pytest
from app.cache.redis_client import RedisVectorStore

def test_index_info_parser_extracts_vector_dimension():
 info=[b'index_name',b'test',b'attributes',[
  [b'identifier',b'tenant',b'attribute',b'tenant',b'type',b'TAG'],
  [b'identifier',b'embedding',b'attribute',b'embedding',b'type',b'VECTOR',b'vector_params',
   [b'algorithm',b'HNSW',b'data_type',b'FLOAT32',b'dim',b'384',b'distance_metric',b'COSINE']]]]
 attrs=RedisVectorStore._index_schema(info)
 assert RedisVectorStore._vector_dimension(attrs)==384

@pytest.mark.asyncio
@pytest.mark.skipif(os.getenv('RUN_REDIS_INTEGRATION')!='1',reason='requires an isolated Redis Stack instance and RUN_REDIS_INTEGRATION=1')
async def test_two_redis_clients_share_counters_and_expiring_entry_count():
 import redis.asyncio as redis
 from app.config import get_settings
 cfg=get_settings(); suffix=uuid.uuid4().hex[:12]
 index=f'semcache_it_{suffix}'; prefix=f'semcache_it_{suffix}:'; item_id='entry-'+suffix
 first=RedisVectorStore(index=index,prefix=prefix); second=RedisVectorStore(index=index,prefix=prefix)
 try:
  await first.connect(cfg.embedding_dimensions); await second.connect(cfg.embedding_dimensions)
  dim=cfg.embedding_dimensions; vector=[1.0]+[0.0]*(dim-1); now=time.time()
  await first.put({'id':item_id,'tenant':'integration','version':'v1','query':'sample','response':'answer','model':'gpt-4o-mini',
    'metadata':{},'created_at':now,'expires_at':now+1,'timestamp':'now','ttl':1,'model_tier':'small','model_tier_rank':1,
    'quality':'balanced','quality_rank':2,'provider':'mock','generation_config':{'temperature':0},'generation_config_hash':'a'*64,'embedding':vector},1)
  await first.record_event('integration','miss'); await second.record_event('integration','exact')
  stats=await second.stats('integration')
  assert stats['misses']==1 and stats['hits']==1 and stats['exact_hits']==1 and stats['entries']==1
  await asyncio.sleep(1.2)
  stats=await first.stats('integration')
  assert stats['entries']==0 and stats['misses']==1 and stats['hits']==1
 finally:
  if first.client:
   try: await first.client.execute_command('FT.DROPINDEX',index,'DD')
   except Exception: pass
  await first.close(); await second.close()

@pytest.mark.asyncio
async def test_redis_knn_search_applies_quality_provider_and_config_filters():
 class CaptureClient:
  def __init__(self): self.args=None
  async def execute_command(self,*args): self.args=args; return [0]
 client=CaptureClient(); store=RedisVectorStore(); store.client=client
 await store.search([1.0,0.0],'tenant-a','v2','high','openai','a'*64,3,limit=5)
 query=client.args[2]
 assert '@tenant:{tenant\\-a}' in query and '@version:{v2}' in query
 assert '@quality_rank:[3 +inf]' in query and '@model_tier_rank:[3 +inf]' in query
 assert '@provider:{openai}' in query and '@generation_config_hash:{' + 'a'*64 + '}' in query

@pytest.mark.asyncio
@pytest.mark.skipif(os.getenv('RUN_REDIS_INTEGRATION')!='1',reason='requires an isolated Redis Stack instance and RUN_REDIS_INTEGRATION=1')
async def test_real_redis_exact_lookup_bypasses_rejecting_semantic_validator(monkeypatch):
 from app.cache.semantic_cache import SemanticCache
 import app.cache.semantic_cache as semantic_module
 import app.cache.redis_client as redis_module
 from app.config import get_settings
 suffix=uuid.uuid4().hex[:12]; index=f'semcache_exact_{suffix}'; prefix=f'semcache_exact_{suffix}:'
 # Force Redis on: this test is about two instances sharing one real Redis Stack.
 cfg=get_settings().model_copy(update={'semantic_cache_experimental_enabled':True,'redis_enabled':True})
 monkeypatch.setattr(semantic_module,'get_settings',lambda:cfg)
 base_store=redis_module.RedisVectorStore
 class IsolatedStore(base_store):
  def __init__(self): super().__init__(index=index,prefix=prefix)
 monkeypatch.setattr(redis_module,'RedisVectorStore',IsolatedStore)
 class RejectValidator:
  calls=0
  def status(self): return {'enabled':True,'available':True}
  async def ascore_pairs(self,pairs): self.calls+=1; return [0.0 for _ in pairs]
 class UnavailableEmbeddings:
  available=False; error='embedding weights unavailable'
  dimensions=cfg.embedding_dimensions
 validator=RejectValidator(); first=SemanticCache(embeddings=UnavailableEmbeddings())
 second=SemanticCache(embeddings=UnavailableEmbeddings(),semantic_validator=validator)
 try:
  await first.connect(); await second.connect()
  await first.store('Cache cross-instance exact record','exact answer','gpt-4o-mini','redis-real-exact')
  hit=await second.lookup('cache cross-instance exact record','redis-real-exact')
  assert hit and hit['cache_type']=='exact' and hit['entry'].response=='exact answer'
  assert validator.calls==0
 finally:
  if first.redis and first.redis.client:
   try: await first.redis.client.execute_command('FT.DROPINDEX',index,'DD')
   except Exception: pass
  await first.close(); await second.close()
