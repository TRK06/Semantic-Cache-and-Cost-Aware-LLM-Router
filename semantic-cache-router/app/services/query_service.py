import asyncio, hashlib, json, time, uuid, logging, math
from app.cache.semantic_cache import SemanticCache, default_generation_config
from app.cache.embeddings import EmbeddingUnavailable
from app.core.exceptions import BudgetExceededError, CoalescingTimeoutError
from app.config import get_settings
from app.llm.streaming import emit
from app.llm.provider import Provider
from app.llm.cost_calculator import CostCalculator, estimate_tokens
from app.routing.router import ModelRouter
from app.database.connection import session_factory
from app.database.models import RequestEvent
from app.services.budget_ledger import BudgetLedger
from app.services.budget_policy import BudgetPolicy
from app.monitoring.metrics import (ACTUAL_COST, BUDGET_RECONCILIATION_FAILURES,
                                    COST, UNKNOWN_MODEL_PRICING)

log=logging.getLogger(__name__)
_UNSET=object()

class QueryService:
    def __init__(self,cache=None,provider=None,router=None,budget_ledger=None):
        self.cache=cache or SemanticCache(); self.provider=provider or Provider(); self.router=router or ModelRouter()
        self.costs=CostCalculator(); self.budgets=budget_ledger or BudgetLedger()
        self._coalesce_locks={}; self._coalesce_guard=asyncio.Lock()

    async def _available_monthly_budget(self,tenant:str,cap=_UNSET)->float|None:
        if cap is _UNSET:
            try: cap=await BudgetPolicy().monthly_cap(tenant)
            except Exception: cap=get_settings().monthly_budget_usd
        try:return await self.budgets.available(tenant,cap)
        except Exception:
            log.error('monthly_budget_read_failed tenant=%s',tenant)
            return 0.0 if cap is not None else None

    def _coalesce_key(self,request,tenant,cfg):
        payload={'tenant':tenant,'version':request.knowledge_base_version,'metadata':request.metadata or {},
                 'query':' '.join(request.query.casefold().split()),'quality':request.quality,
                 'provider':cfg.llm_provider,'generation':default_generation_config()}
        raw=json.dumps(payload,sort_keys=True,separators=(',',':'),ensure_ascii=False)
        return hashlib.sha256(raw.encode()).hexdigest()

    async def run(self,request,tenant:str):
        cfg=get_settings()
        eligible=(request.use_cache and cfg.cache_enabled and self.cache.cache_safe(request.query))
        if not eligible:return await self._run_once(request,tenant)
        key=self._coalesce_key(request,tenant,cfg)
        async with self._coalesce_guard:
            slot=self._coalesce_locks.get(key)
            if slot is None:slot=[asyncio.Lock(),0]; self._coalesce_locks[key]=slot
            slot[1]+=1
        lock=slot[0]; acquired=False
        try:
            try:
                await asyncio.wait_for(lock.acquire(),timeout=cfg.request_coalesce_timeout_seconds); acquired=True
            except asyncio.TimeoutError as exc:
                raise CoalescingTimeoutError(cfg.request_coalesce_timeout_seconds) from exc
            return await self._run_once(request,tenant)
        finally:
            if acquired:lock.release()
            async with self._coalesce_guard:
                slot[1]-=1
                if slot[1]==0 and self._coalesce_locks.get(key) is slot:self._coalesce_locks.pop(key,None)

    @staticmethod
    def _tokens(value,fallback):
        try:
            count=int(value)
            return count if count>=0 else fallback
        except (TypeError,ValueError,OverflowError):return fallback

    @staticmethod
    def _actual_usd(value):
        if value is None or isinstance(value,bool):return None
        try:
            value=float(value)
            return value if math.isfinite(value) and value>=0 else None
        except (TypeError,ValueError,OverflowError):return None

    async def _run_once(self,request,tenant:str):
        started=time.perf_counter(); rid=str(uuid.uuid4()); cfg=get_settings(); query=request.query
        if len(query)>cfg.request_max_chars:raise ValueError('Query exceeds configured size limit')
        input_tokens=estimate_tokens(query); embedding_ms=lookup_ms=llm_ms=0.0
        generation_config=default_generation_config()
        provider_name=getattr(self.provider,'name',cfg.llm_provider)
        preview=request.query_preview or query[:500]
        conversation_id=getattr(request,'conversation_id',None)
        reservation_id=None; reservation_amount=0.0; final_estimated_cost=0.0
        billable_calls=[]; decision=self.router.choose(query,request.quality,strategy=request.routing_strategy)
        policy=BudgetPolicy()
        try:
            monthly_cap=await policy.monthly_cap(tenant)
            tenant_request_cap=await policy.request_cap(tenant)
        except Exception:
            log.error('budget_policy_read_failed tenant=%s',tenant)
            monthly_cap=cfg.monthly_budget_usd; tenant_request_cap=None
        request_cap=request.max_cost_usd if request.max_cost_usd is not None else tenant_request_cap
        try:
            if request.use_cache and cfg.cache_enabled:
                try:
                    lookup_start=time.perf_counter()
                    hit=await self.cache.lookup(query,tenant,request.knowledge_base_version,request.metadata,
                        quality=request.quality,provider=provider_name,generation_config=generation_config)
                    lookup_ms=(time.perf_counter()-lookup_start)*1000
                except EmbeddingUnavailable:
                    hit=None; log.warning('cache_bypassed_embedding_unavailable backend=%s',self.cache.embeddings.backend)
                if hit:
                    embedding_ms=float(hit.get('embedding_ms',0.0))
                    entry=hit['entry']; baseline=self.costs.baseline_large(input_tokens,estimate_tokens(entry.response))
                    total=(time.perf_counter()-started)*1000
                    routing={'selected_model':entry.model,'reason':'Compatible cache hit; zero generation cost',
                        'complexity':decision.complexity,'estimated_cost_usd':0.0,'fallback_model':None,
                        'strategy':request.routing_strategy}
                    result={'request_id':rid,'answer':entry.response,'model':entry.model,'provider':provider_name,
                        'cache_hit':True,'cache_type':hit['cache_type'],'cache_entry_id':entry.id,
                        'similarity':round(hit['similarity'],4),
                        'semantic_validation_score':hit.get('validation_score'),'input_tokens':0,'output_tokens':0,
                        'estimated_cost_usd':0.0,'actual_cost_usd':None,'pricing_version':cfg.pricing_version,
                        'pricing_rule':'cache_hit_no_generation','usage_source':'cache',
                        'estimated_savings_usd':round(baseline,8),'latency_ms':total,'routing':routing,'status':'success'}
                    await self._record(rid,tenant,entry.model,0,0,0,None,cfg.pricing_version,'cache_hit_no_generation',
                        'cache',baseline,True,hit['cache_type'],embedding_ms,lookup_ms,0,total,routing,'success',
                        provider=provider_name,query_preview=preview,cache_entry_id=entry.id,
                        similarity=round(hit['similarity'],4),semantic_validation_score=hit.get('validation_score'),
                        conversation_id=conversation_id)
                    return result

            cap=monthly_cap
            for reserve_attempt in range(3):
                available=await self._available_monthly_budget(tenant,cap)
                decision=self.router.choose(query,request.quality,request_cap,
                    strategy=request.routing_strategy,monthly_budget_usd=available)
                # Fail before the provider call if the selected configured model has no price.
                self.costs.resolve(decision.selected_model)
                reservation_amount=self.costs.conservative_estimate(
                    decision.estimated_input_tokens,decision.estimated_output_tokens)
                try:
                    reservation_id=await self.budgets.reserve(tenant,reservation_amount,cap)
                    break
                except BudgetExceededError:
                    if reserve_attempt==2:raise

            failed=set(); selected=decision.selected_model; route=decision.as_dict(); generated=None
            for attempt in range(2):
                try:
                    llm_start=time.perf_counter()
                    emit({'type':'model','model':selected,'attempt':attempt+1,'reason':route.get('reason')})
                    generated=await self.provider.generate(query,selected)
                    llm_ms+=(time.perf_counter()-llm_start)*1000
                    requested_model=getattr(generated,'requested_model',None) or selected
                    returned_model=str(getattr(generated,'model',None) or '')
                    call_input=self._tokens(getattr(generated,'input_tokens',None),estimate_tokens(query,returned_model))
                    call_output=self._tokens(getattr(generated,'output_tokens',None),estimate_tokens(getattr(generated,'answer',''),returned_model))
                    # Establish a nonzero-or-conservative fallback charge immediately after a
                    # successful provider response, before any downstream accounting can fail.
                    fallback_cost=self.costs.conservative_estimate(call_input,call_output)
                    provenance=self.costs.estimate_with_provenance(returned_model,call_input,call_output,
                        requested_model=requested_model,conservative_unknown=True)
                    call_cost=float(provenance['estimated_cost_usd'])
                    actual=self._actual_usd(getattr(generated,'actual_cost_usd',None))
                    billable_calls.append({'model':returned_model,'input_tokens':call_input,'output_tokens':call_output,
                        'estimated_cost_usd':call_cost,'actual_cost_usd':actual,'pricing_version':provenance['pricing_version'],
                        'pricing_rule':provenance['pricing_rule'],'usage_source':getattr(generated,'usage_source','estimated')})
                    final_estimated_cost=sum(item['estimated_cost_usd'] for item in billable_calls)
                    if provenance['pricing_rule']=='conservative_max_configured_rates_unknown_provider_model':
                        UNKNOWN_MODEL_PRICING.inc()
                    if final_estimated_cost>reservation_amount and reservation_id:
                        delta=final_estimated_cost-reservation_amount
                        if await self.budgets.increase(reservation_id,delta,cap):reservation_amount+=delta
                        else:log.warning('budget_hold_below_final_estimate request_id=%s',rid)
                    if not getattr(generated,'answer','').strip():raise RuntimeError('Provider returned an empty answer')
                    break
                except Exception as exc:
                    failed.add(selected)
                    if attempt==1 or decision.fallback_model is None:raise
                    # Any partially streamed text came from the failed model; the client must discard it.
                    emit({'type':'reset','reason':f'{selected} failed ({type(exc).__name__}); trying fallback model'})
                    available=await self._available_monthly_budget(tenant,cap)
                    account_available=available
                    if cap is not None and reservation_id:account_available+=reservation_amount
                    fallback_decision=self.router.choose(query,request.quality,request_cap,failed,
                        strategy=request.routing_strategy,monthly_budget_usd=account_available)
                    fallback_hold=self.costs.conservative_estimate(
                        fallback_decision.estimated_input_tokens,fallback_decision.estimated_output_tokens)
                    delta=max(0.0,fallback_hold-reservation_amount)
                    if not await self.budgets.increase(reservation_id,delta,cap):raise exc
                    reservation_amount+=delta
                    decision=fallback_decision; selected=decision.selected_model; route=decision.as_dict()
                    route['reason']='Fallback after '+type(exc).__name__
            if generated is None:raise RuntimeError('No configured model could serve this request')

            cost=final_estimated_cost
            total_input=sum(item['input_tokens'] for item in billable_calls)
            total_output=sum(item['output_tokens'] for item in billable_calls)
            actual_complete=bool(billable_calls) and all(item['actual_cost_usd'] is not None for item in billable_calls)
            actual_cost=sum(item['actual_cost_usd'] for item in billable_calls) if actual_complete else None
            usage_sources={item['usage_source'] for item in billable_calls}
            usage_source=next(iter(usage_sources)) if len(usage_sources)==1 else 'mixed'
            pricing_versions=';'.join(dict.fromkeys(item['pricing_version'] for item in billable_calls))[:64]
            pricing_rules=';'.join(dict.fromkeys(item['pricing_rule'] for item in billable_calls))[:96]
            baseline=self.costs.baseline_large(total_input,total_output); savings=max(0.0,baseline-cost)
            stored_entry=None
            if request.use_cache and cfg.cache_enabled:
                try:
                    stored_entry=await self.cache.store(query,generated.answer,generated.model,tenant,request.knowledge_base_version,
                        request.metadata,quality=request.quality,provider=provider_name,generation_config=generation_config)
                except EmbeddingUnavailable:log.warning('cache_store_skipped_embedding_unavailable backend=%s',self.cache.embeddings.backend)
            cache_entry_id=getattr(stored_entry,'id',None)
            latency=(time.perf_counter()-started)*1000
            result={'request_id':rid,'answer':generated.answer,'model':generated.model,'provider':provider_name,
                'cache_hit':False,'cache_type':None,'cache_entry_id':cache_entry_id,
                'similarity':None,'semantic_validation_score':None,'input_tokens':total_input,'output_tokens':total_output,
                'estimated_cost_usd':round(cost,8),'actual_cost_usd':None if actual_cost is None else round(actual_cost,8),
                'pricing_version':pricing_versions,'pricing_rule':pricing_rules,'usage_source':usage_source,
                'estimated_savings_usd':round(savings,8),'latency_ms':latency,'routing':route,'status':'success'}
            await self._record(rid,tenant,generated.model,total_input,total_output,cost,actual_cost,pricing_versions,
                pricing_rules,usage_source,savings,False,None,embedding_ms,lookup_ms,llm_ms,latency,route,'success',
                provider=provider_name,query_preview=preview,cache_entry_id=cache_entry_id,
                conversation_id=conversation_id)
            COST.inc(cost)
            if actual_cost is not None:ACTUAL_COST.inc(actual_cost)
            return result
        except BudgetExceededError as exc:
            latency=(time.perf_counter()-started)*1000
            routing={'reason':str(exc),'budget_type':exc.budget_type,'max_cost_usd':exc.limit_usd,
                'minimum_estimated_cost_usd':exc.minimum_estimated_cost_usd,'strategy':request.routing_strategy}
            await self._record(rid,tenant,None,input_tokens,0,0,None,cfg.pricing_version,'not_applicable','none',0,
                False,None,embedding_ms,lookup_ms,llm_ms,latency,routing,'budget_exceeded',type(exc).__name__,
                provider=provider_name,query_preview=preview,conversation_id=conversation_id)
            raise
        except Exception as exc:
            latency=(time.perf_counter()-started)*1000
            total_input=sum(item['input_tokens'] for item in billable_calls)
            total_output=sum(item['output_tokens'] for item in billable_calls)
            error_cost=final_estimated_cost
            actuals=[item['actual_cost_usd'] for item in billable_calls]
            actual_total=sum(actuals) if actuals and all(value is not None for value in actuals) else None
            rules=';'.join(dict.fromkeys(item['pricing_rule'] for item in billable_calls))[:96] or 'not_resolved'
            versions=';'.join(dict.fromkeys(item['pricing_version'] for item in billable_calls))[:64] or cfg.pricing_version
            usage='mixed' if len({item['usage_source'] for item in billable_calls})>1 else (billable_calls[-1]['usage_source'] if billable_calls else 'unknown')
            model=billable_calls[-1]['model'] if billable_calls else None
            await self._record(rid,tenant,model,total_input or input_tokens,total_output,error_cost,actual_total,versions,rules,
                usage,0,False,None,embedding_ms,lookup_ms,llm_ms,latency,decision.as_dict(),'error',type(exc).__name__,
                provider=provider_name,query_preview=preview,conversation_id=conversation_id)
            log.warning('request_failed request_id=%s error_type=%s',rid,type(exc).__name__)
            raise
        finally:
            if reservation_id:
                try:await self.budgets.reconcile(reservation_id,final_estimated_cost)
                except Exception as exc:
                    BUDGET_RECONCILIATION_FAILURES.inc()
                    log.error('budget_reconciliation_failed request_id=%s error_type=%s',rid,type(exc).__name__)

    async def _record(self,rid,tenant,model,it,ot,cost,actual_cost,pricing_version,pricing_rule,usage_source,savings,
                      hit,cache_type,emb_ms,lookup_ms,llm_ms,total_ms,routing,status,*error,
                      provider=None,query_preview=None,cache_entry_id=None,similarity=None,
                      semantic_validation_score=None,conversation_id=None):
        try:
            factory=session_factory()
            async with factory() as session:
                session.add(RequestEvent(id=rid,tenant_id=tenant,model=model,provider=provider,
                    query_preview=query_preview,input_tokens=it,output_tokens=ot,
                    estimated_cost_usd=cost if cost is not None else 0.0,actual_cost_usd=actual_cost,
                    pricing_version=pricing_version,pricing_rule=pricing_rule,usage_source=usage_source,
                    estimated_savings_usd=savings,cache_hit=hit,cache_type=cache_type,
                    cache_entry_id=cache_entry_id,similarity=similarity,
                    semantic_validation_score=semantic_validation_score,conversation_id=conversation_id,
                    embedding_ms=emb_ms,cache_lookup_ms=lookup_ms,llm_ms=llm_ms,total_ms=total_ms,routing=routing,
                    status=status,error=error[0] if error else None))
                await session.commit()
        except Exception as exc:log.error('telemetry_write_failed error_type=%s',type(exc).__name__)
