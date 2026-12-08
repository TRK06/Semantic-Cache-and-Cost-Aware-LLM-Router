import asyncio, hashlib, json, time, uuid
import math
from collections import defaultdict
from dataclasses import dataclass, asdict, field
from datetime import datetime, timezone
from app.cache.embeddings import EmbeddingService, EmbeddingUnavailable, cosine_similarity, normalize_query
from app.config import get_settings
from app.cache.semantic_validator import CrossEncoderSemanticValidator
from app.cache.intent_safety import detect_intent_conflict

QUALITY_RANK={'economy':1,'balanced':2,'high':3}
MIN_TIER_FOR_QUALITY={'economy':1,'balanced':1,'high':3}

def config_fingerprint(config:dict) -> str:
    raw=json.dumps(config or {},sort_keys=True,separators=(',',':'),ensure_ascii=False)
    return hashlib.sha256(raw.encode()).hexdigest()

def default_generation_config() -> dict:
    cfg=get_settings()
    return {'max_output_tokens':cfg.estimated_output_tokens,'temperature':cfg.llm_temperature,'prompt_version':'v1',
            'model_policy':{'small':cfg.small_model,'large':cfg.large_model}}

@dataclass
class CacheEntry:
    id:str; tenant:str; version:str; query:str; response:str; model:str|None; embedding:list[float]; metadata:dict; created_at:float; expires_at:float
    model_tier:str='small'; model_tier_rank:int=1; quality:str='balanced'; quality_rank:int=2; provider:str='mock'
    generation_config:dict=field(default_factory=dict); generation_config_hash:str=''; exact_key:str=''

def exact_cache_key(query:str,tenant:str,version:str,metadata:dict,provider:str,generation_hash:str)->str:
    payload={'query':normalize_query(query),'tenant':tenant,'version':version,'metadata':metadata or {},
             'provider':provider,'generation_config_hash':generation_hash}
    raw=json.dumps(payload,sort_keys=True,separators=(',',':'),ensure_ascii=False)
    return hashlib.sha256(raw.encode()).hexdigest()

class SemanticCache:
    def __init__(self, embeddings=None, semantic_validator=None):
        self.embeddings=embeddings or EmbeddingService(); self.items:dict[str,CacheEntry]={}; self.lock=asyncio.Lock(); self.redis=None; self.redis_ok=False
        self.redis_state='disabled'; self.redis_error=None
        self.counts=defaultdict(lambda:{'hits':0,'misses':0,'semantic_hits':0,'exact_hits':0,
            'intent_rejected':0,'validator_rejected':0,'validator_errors':0,'semantic_disabled':0})
        cfg=get_settings()
        self.semantic_validator=semantic_validator if semantic_validator is not None else (
            CrossEncoderSemanticValidator(cfg.semantic_validator_model)
            if cfg.semantic_cache_experimental_enabled and cfg.semantic_validator_enabled else None)

    async def connect(self):
        cfg=get_settings()
        if not cfg.redis_enabled: self.redis_state='disabled'; return
        try:
            from app.cache.redis_client import RedisVectorStore
            self.redis=RedisVectorStore(); await self.redis.connect(self.embeddings.dimensions); self.redis_ok=True; self.redis_state='connected'
        except Exception as exc:
            self.redis=None; self.redis_ok=False; self.redis_state='unavailable'; self.redis_error=f'{type(exc).__name__}: {exc}'

    async def close(self):
        if self.redis:
            try: await self.redis.close()
            except Exception: pass

    @staticmethod
    def cache_safe(query: str) -> bool:
        q=query.casefold()
        unsafe=['my password','my ssn','social security number','api key','access token','my account balance','my medical record','my email is','my phone number is']
        context=['this document','the attached','above conversation','previous message','my file','my code','based on the previous']
        return not any(x in q for x in unsafe+context)

    # Strict metadata rule: cached and requested dictionaries must be identical.
    # Omitted or additional dimensions are never treated as a wildcard.
    def _metadata_match(self, stored:dict, requested:dict): return (stored or {})==(requested or {})

    def _model_tier(self,model):
        cfg=get_settings()
        name=(model or '').lower()
        if model==cfg.small_model or 'mini' in name or 'small' in name: return 'small',1
        if model==cfg.large_model or any(x in name for x in ('opus','large')) or ('gpt-4o' in name and 'mini' not in name): return 'large',3
        return 'small',1

    def _compatible(self,entry,quality,provider,generation_hash):
        requested_rank=QUALITY_RANK.get(quality,2)
        quality_rank=int(getattr(entry,'quality_rank',QUALITY_RANK.get(getattr(entry,'quality',''),0)) or 0)
        model_rank=int(getattr(entry,'model_tier_rank',0) or 0)
        return (quality_rank>=requested_rank and model_rank>=MIN_TIER_FOR_QUALITY.get(quality,1)
                and getattr(entry,'provider',None)==provider
                and getattr(entry,'generation_config_hash',None)==generation_hash)

    async def _record_event(self,tenant,event):
        from app.monitoring.metrics import CACHE_LOOKUP_EVENTS
        local=self.counts[tenant]
        if event=='miss':
            local['misses']+=1; CACHE_LOOKUP_EVENTS.labels(outcome='miss').inc()
        elif event in {'exact','semantic'}:
            local['hits']+=1; local['exact_hits' if event=='exact' else 'semantic_hits']+=1
            CACHE_LOOKUP_EVENTS.labels(outcome='exact_hit' if event=='exact' else 'semantic_hit').inc()
        elif event in {'intent_rejected','validator_rejected','validator_errors','semantic_disabled'}:
            key='validator_errors' if event=='validator_errors' else event
            local[key]+=1; CACHE_LOOKUP_EVENTS.labels(outcome=event.rstrip('s')).inc()
        if self.redis_ok:
            try: await self.redis.record_event(tenant,event)
            except Exception as exc:
                self.redis_ok=False; self.redis_state='unavailable'; self.redis_error=f'{type(exc).__name__}: {exc}'

    async def lookup(self, query:str, tenant:str, version:str='default', metadata:dict|None=None, threshold:float|None=None,
                     vector:list[float]|None=None, quality='balanced', provider=None, generation_config:dict|None=None):
        cfg=get_settings(); metadata=metadata or {}; threshold=cfg.semantic_threshold if threshold is None else threshold
        provider=provider or cfg.llm_provider; generation_config=generation_config or default_generation_config(); gen_hash=config_fingerprint(generation_config)
        if not cfg.cache_enabled or not self.cache_safe(query):
            await self._record_event(tenant,'miss'); return None
        now=time.time(); norm=normalize_query(query)
        exact_key=exact_cache_key(query,tenant,version,metadata,provider,gen_hash)
        async with self.lock:
            for k,v in list(self.items.items()):
                if v.expires_at<=now: self.items.pop(k,None)
            exact=next((e for e in self.items.values() if e.tenant==tenant and e.version==version and normalize_query(e.query)==norm
                        and self._metadata_match(e.metadata,metadata) and self._compatible(e,quality,provider,gen_hash)),None)
        if exact:
            await self._record_event(tenant,'exact')
            return {'entry':exact,'similarity':1.0,'cache_type':'exact','embedding_ms':0.0,'validation_score':None}
        if self.redis_ok:
            try:
                remote_exact=await self.redis.get_exact(exact_key)
                remote_exact.sort(key=lambda obj:(int(obj.get('quality_rank') or 0),int(obj.get('model_tier_rank') or 0)),reverse=True)
                for obj in remote_exact:
                    try:
                        entry=self._entry_from_remote(obj,[],now,cfg.cache_ttl_seconds)
                        if (normalize_query(entry.query)==norm and entry.tenant==tenant and entry.version==version
                            and self._metadata_match(entry.metadata,metadata)
                            and self._compatible(entry,quality,provider,gen_hash)):
                            await self._record_event(tenant,'exact')
                            return {'entry':entry,'similarity':1.0,'cache_type':'exact','embedding_ms':0.0,'validation_score':None}
                    except (KeyError,ValueError,TypeError, json.JSONDecodeError):
                        continue
            except Exception as exc:
                self.redis_ok=False; self.redis_state='unavailable'; self.redis_error=f'{type(exc).__name__}: {exc}'
        if not getattr(cfg,'semantic_cache_experimental_enabled',False):
            await self._record_event(tenant,'semantic_disabled')
            await self._record_event(tenant,'miss')
            return None
        if not self.embeddings.available:
            await self._record_event(tenant,'miss')
            return None
        embed_start=time.perf_counter()
        try:
            vector=vector if vector is not None else await self.embeddings.aencode(query)
        except EmbeddingUnavailable:
            await self._record_event(tenant,'miss')
            return None
        embedding_ms=(time.perf_counter()-embed_start)*1000
        async with self.lock:
            candidates=[(cosine_similarity(vector,e.embedding),e) for e in self.items.values()
                        if e.tenant==tenant and e.version==version and self._metadata_match(e.metadata,metadata)
                        and self._compatible(e,quality,provider,gen_hash) and e.embedding]
        if self.redis_ok:
            try:
                remote=await self.redis.search(vector,tenant,version,quality,provider,gen_hash,MIN_TIER_FOR_QUALITY.get(quality,1),limit=10)
                for obj in remote:
                    try:
                        if not self._metadata_match(obj.get('metadata') or {},metadata): continue
                        entry=self._entry_from_remote(obj,vector,now,cfg.cache_ttl_seconds)
                        if not self._compatible(entry,quality,provider,gen_hash): continue
                        similarity=max(-1.0,min(1.0,1-float(obj.get('_distance',1))))
                        if similarity>=threshold: candidates.append((similarity,entry))
                    except (KeyError,ValueError,TypeError): continue
            except Exception as exc:
                self.redis_ok=False; self.redis_state='unavailable'; self.redis_error=f'{type(exc).__name__}: {exc}'
        unique={candidate[1].id:candidate for candidate in candidates if candidate[0]>=threshold}
        threshold_candidates=sorted(unique.values(),key=lambda x:x[0],reverse=True)
        eligible=[]
        for candidate in threshold_candidates:
            if detect_intent_conflict(query,candidate[1].query) is not None:
                await self._record_event(tenant,'intent_rejected')
            else:
                eligible.append(candidate)
        validation_score=None
        if eligible and self.semantic_validator is not None:
            cfg=get_settings(); shortlist=eligible[:cfg.semantic_validator_max_candidates]
            try:
                scores=await self.semantic_validator.ascore_pairs([(query,item.query) for _,item in shortlist])
                if len(scores)!=len(shortlist) or any(not math.isfinite(float(score)) or not 0<=float(score)<=1 for score in scores):
                    raise ValueError('Semantic validator returned invalid score count or range')
            except Exception:
                await self._record_event(tenant,'validator_errors')
                for _ in shortlist: await self._record_event(tenant,'validator_rejected')
                await self._record_event(tenant,'miss')
                return None
            accepted=None
            for candidate,score in zip(shortlist,scores):
                if float(score)>=cfg.semantic_validator_threshold:
                    accepted=(candidate,float(score)); break
                await self._record_event(tenant,'validator_rejected')
            if accepted:
                best,validation_score=accepted
                await self._record_event(tenant,'semantic')
                return {'entry':best[1],'similarity':best[0],'cache_type':'semantic','embedding_ms':embedding_ms,'validation_score':validation_score}
        elif eligible:
            best=eligible[0]
            await self._record_event(tenant,'semantic')
            return {'entry':best[1],'similarity':best[0],'cache_type':'semantic','embedding_ms':embedding_ms,'validation_score':None}
        await self._record_event(tenant,'miss'); return None

    def _entry_from_remote(self,obj,vector,now,default_ttl):
        generation_config=obj.get('generation_config') or {}
        if isinstance(generation_config,str): generation_config=json.loads(generation_config)
        return CacheEntry(id=str(obj['id']),tenant=str(obj['tenant']),version=str(obj['version']),query=str(obj['query']),response=str(obj['response']),
          model=obj.get('model') or None,embedding=vector,metadata=obj.get('metadata') or {},created_at=now,expires_at=now+int(obj.get('ttl',default_ttl)),
          model_tier=str(obj.get('model_tier') or 'small'),model_tier_rank=int(obj.get('model_tier_rank') or 0),quality=str(obj.get('quality') or ''),
          quality_rank=int(obj.get('quality_rank') or 0),provider=str(obj.get('provider') or ''),generation_config=generation_config,
          generation_config_hash=str(obj.get('generation_config_hash') or ''),exact_key=str(obj.get('exact_key') or ''))

    async def store(self, query:str, response:str, model:str|None, tenant:str, version:str='default', metadata:dict|None=None,
                    quality='balanced',provider=None,generation_config:dict|None=None):
        if not get_settings().cache_enabled or not self.cache_safe(query): return None
        cfg=get_settings(); provider=provider or cfg.llm_provider; generation_config=generation_config or default_generation_config()
        model_tier,model_tier_rank=self._model_tier(model); quality_rank=QUALITY_RANK.get(quality,2); now=time.time()
        try: vector=await self.embeddings.aencode(query) if self.embeddings.available else []
        except EmbeddingUnavailable: vector=[]
        gen_hash=config_fingerprint(generation_config)
        exact_key=exact_cache_key(query,tenant,version,metadata or {},provider,gen_hash)
        item=CacheEntry(id=str(uuid.uuid4()),tenant=tenant,version=version,query=query,response=response,model=model,embedding=vector,
          metadata=metadata or {},created_at=now,expires_at=now+cfg.cache_ttl_seconds,model_tier=model_tier,model_tier_rank=model_tier_rank,
          quality=quality,quality_rank=quality_rank,provider=provider,generation_config=generation_config,generation_config_hash=gen_hash,exact_key=exact_key)
        async with self.lock: self.items[item.id]=item
        if self.redis_ok:
            try: await self.redis.put({**asdict(item),'timestamp':datetime.now(timezone.utc).isoformat(),'ttl':cfg.cache_ttl_seconds},cfg.cache_ttl_seconds)
            except Exception as exc:
                self.redis_ok=False; self.redis_state='unavailable'; self.redis_error=f'{type(exc).__name__}: {exc}'
        return item

    async def invalidate(self, cache_id:str, tenant:str) -> bool:
        async with self.lock: item=self.items.get(cache_id)
        if item:
            if item.tenant!=tenant: return False
            async with self.lock: self.items.pop(cache_id,None)
            if self.redis_ok:
                try: await self.redis.delete(cache_id)
                except Exception as exc: self.redis_ok=False; self.redis_state='unavailable'; self.redis_error=f'{type(exc).__name__}: {exc}'
            return True
        if self.redis_ok:
            try:
                remote=await self.redis.get(cache_id)
                if not remote or remote.get('tenant')!=tenant: return False
                await self.redis.delete(cache_id); return True
            except Exception as exc:
                self.redis_ok=False; self.redis_state='unavailable'; self.redis_error=f'{type(exc).__name__}: {exc}'
        return False

    async def search(self, query:str, tenant:str, version='default', metadata=None, limit=10, quality='balanced',provider=None,generation_config=None):
        cfg=get_settings(); metadata=metadata or {}; provider=provider or cfg.llm_provider
        generation_config=generation_config or default_generation_config(); gen_hash=config_fingerprint(generation_config)
        if not getattr(cfg,'semantic_cache_experimental_enabled',False):
            if not cfg.cache_enabled or not self.cache_safe(query):return []
            now=time.time(); norm=normalize_query(query); key=exact_cache_key(query,tenant,version,metadata,provider,gen_hash)
            async with self.lock:
                exact=[e for e in self.items.values() if e.expires_at>now and e.tenant==tenant and e.version==version
                    and normalize_query(e.query)==norm and self._metadata_match(e.metadata,metadata)
                    and self._compatible(e,quality,provider,gen_hash)]
            rows=[{'cache_id':e.id,'query':e.query,'response':e.response,'model':e.model,'similarity':1.0,
                   'cache_type':'exact','created_at':e.created_at,'expires_at':e.expires_at} for e in exact]
            if self.redis_ok:
                try:
                    for obj in await self.redis.get_exact(key):
                        entry=self._entry_from_remote(obj,[],now,cfg.cache_ttl_seconds)
                        if entry.tenant==tenant and entry.version==version and normalize_query(entry.query)==norm and \
                           self._metadata_match(entry.metadata,metadata) and self._compatible(entry,quality,provider,gen_hash):
                            rows.append({'cache_id':entry.id,'query':entry.query,'response':entry.response,'model':entry.model,
                                'similarity':1.0,'cache_type':'exact','created_at':entry.created_at,'expires_at':entry.expires_at})
                except Exception as exc:
                    self.redis_ok=False; self.redis_state='unavailable'; self.redis_error=f'{type(exc).__name__}: {exc}'
            return rows[:limit]
        if not self.embeddings.available: raise EmbeddingUnavailable(self.embeddings.error or 'Embedding backend unavailable')
        vector=await self.embeddings.aencode(query); now=time.time(); out=[]
        async with self.lock:
            for k,v in list(self.items.items()):
                if v.expires_at<=now: self.items.pop(k,None); continue
                if v.tenant==tenant and v.version==version and self._metadata_match(v.metadata,metadata) and self._compatible(v,quality,provider,gen_hash):
                    out.append({'cache_id':v.id,'query':v.query,'similarity':cosine_similarity(vector,v.embedding),'model':v.model,'model_tier':v.model_tier,'quality':v.quality,'provider':v.provider,'metadata':v.metadata,'expires_at':v.expires_at})
        if self.redis_ok:
            try:
                remote=await self.redis.search(vector,tenant,version,quality,provider,gen_hash,MIN_TIER_FOR_QUALITY.get(quality,1),limit=limit)
                for obj in remote:
                    if not self._metadata_match(obj.get('metadata') or {},metadata): continue
                    entry=self._entry_from_remote(obj,vector,now,get_settings().cache_ttl_seconds)
                    if not self._compatible(entry,quality,provider,gen_hash): continue
                    if any(r['cache_id']==obj['id'] for r in out): continue
                    out.append({'cache_id':obj['id'],'query':obj.get('query',''),'similarity':max(-1.0,min(1.0,1-float(obj.get('_distance',1)))),'model':obj.get('model'),'model_tier':entry.model_tier,'quality':entry.quality,'provider':entry.provider,'metadata':obj.get('metadata') or {},'expires_at':entry.expires_at})
            except Exception as exc:
                self.redis_ok=False; self.redis_state='unavailable'; self.redis_error=f'{type(exc).__name__}: {exc}'
        return sorted(out,key=lambda r:r['similarity'],reverse=True)[:limit]

    def policy_status(self):
        cfg=get_settings()
        validator=(self.semantic_validator.status() if self.semantic_validator is not None else
                   {'enabled':False,'available':None,'failure_policy':'exact_matches_only'})
        configured=bool(getattr(cfg,'semantic_cache_experimental_enabled',False))
        if not configured:status='disabled_by_default'
        elif not self.embeddings.available:status='degraded_embeddings_unavailable'
        elif getattr(cfg,'semantic_validator_enabled',False) and (self.semantic_validator is None or not validator.get('available')):
            status='degraded_validator_unavailable'
        else:status='experimental_enabled'
        return {'mode':'experimental_semantic' if configured else 'exact_only',
                'configured_enabled':configured,
                'effective_semantic_enabled':status=='experimental_enabled',
                'status':status,'failure_policy':'exact_matches_only',
                'intent_conflict_guard':'always_enabled_for_semantic_candidates',
                'validator_required':bool(getattr(cfg,'semantic_validator_enabled',False)),
                'semantic_threshold':cfg.semantic_threshold,
                'semantic_validator':validator}

    async def list_entries(self,tenant:str,search:str|None=None,limit:int=50,offset:int=0):
        limit=max(1,min(200,int(limit))); offset=max(0,int(offset)); now=time.time()
        needle=(search or '').strip().casefold()
        def matches(query,model,cid):
            if not needle: return True
            return needle in (query or '').casefold() or needle in (model or '').casefold() or needle in str(cid).casefold()
        rows=[]
        async with self.lock:
            for key,item in list(self.items.items()):
                if item.expires_at<=now: self.items.pop(key,None); continue
                if item.tenant!=tenant: continue
                if not matches(item.query,item.model,item.id): continue
                rows.append({'cache_id':item.id,'query':item.query,'response_preview':(item.response or '')[:280],
                    'model':item.model,'quality':item.quality,'provider':item.provider,'metadata':item.metadata or {},
                    'cache_type':'semantic' if item.embedding else 'exact',
                    'semantic_eligible':bool(item.embedding),
                    'created_at':datetime.fromtimestamp(item.created_at,timezone.utc).isoformat(),
                    'expires_at':datetime.fromtimestamp(item.expires_at,timezone.utc).isoformat(),
                    'ttl_remaining_seconds':max(0,int(item.expires_at-now)),'source':'process'})
        if self.redis_ok:
            try:
                remote=await self.redis.list_entries(tenant,0,500)
                local_ids={row['cache_id'] for row in rows}
                for obj in remote:
                    cid=str(obj.get('id',''))
                    if not cid or cid in local_ids: continue
                    if not matches(obj.get('query'),obj.get('model'),cid): continue
                    ttl=int(obj.get('ttl') or 0); created_raw=obj.get('timestamp')
                    try:
                        created=datetime.fromisoformat(str(created_raw).replace('Z','+00:00')).timestamp()
                    except Exception:
                        created=now
                    rows.append({'cache_id':cid,'query':obj.get('query',''),'response_preview':(obj.get('response') or '')[:280],
                        'model':obj.get('model'),'quality':obj.get('quality'),'provider':obj.get('provider'),
                        'metadata':obj.get('metadata') or {},'cache_type':'semantic',
                        'semantic_eligible':True,'created_at':datetime.fromtimestamp(created,timezone.utc).isoformat(),
                        'expires_at':datetime.fromtimestamp(created+ttl,timezone.utc).isoformat(),
                        'ttl_remaining_seconds':max(0,int(created+ttl-now)),'source':'redis'})
            except Exception as exc:
                self.redis_ok=False; self.redis_state='unavailable'; self.redis_error=f'{type(exc).__name__}: {exc}'
        rows.sort(key=lambda row:row['created_at'],reverse=True)
        return {'items':rows[offset:offset+limit],'total':len(rows),'limit':limit,'offset':offset,
                'redis_available':self.redis_ok,'redis_state':self.redis_state,
                'semantic_cache_policy':self.policy_status()}

    async def stats(self,tenant:str):
        validator_status=(self.semantic_validator.status() if self.semantic_validator is not None else
                          {'enabled':False,'available':None,'failure_policy':'exact_matches_only'})
        policy=self.policy_status()
        local=self.counts[tenant]
        counters={key:int(local.get(key,0)) for key in ('exact_hits','semantic_hits','intent_rejected','validator_rejected','validator_errors','semantic_disabled')}
        if self.redis_ok:
            try:
                remote=await self.redis.stats(tenant)
                remote.update({'redis_available':True,'statistics_scope':'redis_distributed','global_complete':True,
                  'embedding_backend':self.embeddings.backend,'embedding_error':self.embeddings.error,'threshold':get_settings().semantic_threshold,
                  'semantic_validator':validator_status,'semantic_cache_policy':policy,
                  'exact_hits':remote.get('exact_hits',0),'semantic_hits':remote.get('semantic_hits',0)})
                return remote
            except Exception as exc:
                self.redis_ok=False; self.redis_state='unavailable'; self.redis_error=f'{type(exc).__name__}: {exc}'
        async with self.lock: entries=[v for v in self.items.values() if v.tenant==tenant and v.expires_at>time.time()]
        counts=self.counts[tenant]; total=counts['hits']+counts['misses']
        return {'hits':counts['hits'],'misses':counts['misses'],'exact_hits':counts['exact_hits'],'semantic_hits':counts['semantic_hits'],
          'hit_rate':counts['hits']/total if total else 0,'entries':len(entries),'redis_available':False,
          'statistics_scope':'process_local_fallback' if get_settings().redis_enabled else 'process_local',
          'global_complete':False,'redis_state':self.redis_state,'redis_error':self.redis_error,
          'embedding_backend':self.embeddings.backend,'embedding_error':self.embeddings.error,'threshold':get_settings().semantic_threshold,
          'semantic_validator':validator_status,'semantic_cache_policy':policy,**counters}
