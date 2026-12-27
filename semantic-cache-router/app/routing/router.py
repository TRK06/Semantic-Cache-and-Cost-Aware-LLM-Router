from dataclasses import dataclass, asdict
from app.config import get_settings
from app.core.exceptions import BudgetExceededError
from app.llm.cost_calculator import estimate_tokens, CostCalculator

@dataclass
class RoutingDecision:
    selected_model: str
    reason: str
    complexity: str
    estimated_cost_usd: float
    fallback_model: str | None
    strategy: str = 'rules'
    estimated_input_tokens: int = 0
    estimated_output_tokens: int = 0
    budget_type: str | None = None
    def as_dict(self): return asdict(self)

class ComplexityClassifier:
    COMPLEX_TERMS={'prove','derive','compare','evaluate','debug','architecture','trade-off','tradeoff','step-by-step','analyze','reason'}
    def classify(self, query: str) -> str:
        q=query.lower(); words=q.split()
        score=sum(term in q for term in self.COMPLEX_TERMS) + (len(words)>70) + (q.count('?')>2)
        if score >= 2 or any(x in q for x in ('write a program','design a system','multi-step')): return 'complex'
        if len(words)<12 and not any(x in q for x in ('explain','why','how')): return 'simple'
        return 'moderate'

class ModelRouter:
    def __init__(self): self.cfg=get_settings(); self.costs=CostCalculator(); self.classifier=ComplexityClassifier()

    def choose(self, query: str, quality: str='balanced', max_cost_usd: float|None=None,
               failed_models: set[str]|None=None, strategy='rules',
               monthly_budget_usd:float|None=None) -> RoutingDecision:
        failed_models=failed_models or set(); complexity=self.classifier.classify(query)
        it=estimate_tokens(query); ot=self.cfg.estimated_output_tokens
        small,large=self.cfg.small_model,self.cfg.large_model
        profiles={small:{'capability':1,'latency':.25},large:{'capability':3,'latency':.8}}
        costs={model:self.costs.estimate(model,it,ot) for model in profiles}
        min_tier={'economy':1,'balanced':1,'high':3}.get(quality,2)
        eligible=[model for model,p in profiles.items() if p['capability']>=min_tier and model not in failed_models]
        if not eligible:
            raise RuntimeError('No configured model satisfies the requested quality and availability policy')
        # Treat request and month-to-date limits as independent constraints; a model must satisfy both.
        within_request=[m for m in eligible if max_cost_usd is None or costs[m]<=max_cost_usd]
        within_month=[m for m in eligible if monthly_budget_usd is None or costs[m]<=monthly_budget_usd]
        allowed=[m for m in eligible if m in within_request and m in within_month]
        if not allowed:
            if max_cost_usd is not None and not within_request:
                raise BudgetExceededError('request',max_cost_usd,min(costs[m] for m in eligible))
            if monthly_budget_usd is not None and not within_month:
                raise BudgetExceededError('monthly',monthly_budget_usd,min(costs[m] for m in eligible))
            # Both caps can independently admit a model but not the same model.
            limits=[(v,k) for v,k in ((max_cost_usd,'request'),(monthly_budget_usd,'monthly')) if v is not None]
            limit,budget_type=min(limits) if limits else (0.0,'request')
            raise BudgetExceededError(budget_type,limit,min(costs[m] for m in eligible))

        if strategy=='scoring':
            target=max({'simple':1,'moderate':2,'complex':3}[complexity],{'economy':1,'balanced':2,'high':3}.get(quality,2))
            large_cost=max(costs[large],1e-12)
            ranked=[]
            for model in allowed:
                profile=profiles[model]
                score=2*abs(profile['capability']-target)+.5*(costs[model]/large_cost)+.2*profile['latency']
                ranked.append((score,model))
            score,preferred=min(ranked)
            reason=f'Scoring strategy selected lowest composite capability/cost/latency score ({score:.3f})'
        else:
            preferred=large if quality=='high' or complexity=='complex' else small
            if preferred not in allowed:
                preferred=min(allowed,key=lambda model:costs[model])
                reason='Selected the lowest-cost model satisfying quality and budget constraints'
            else:
                reason='High quality requested' if quality=='high' else ('Complex or multi-step query' if complexity=='complex' else 'Simple/moderate query routed to lower-cost model')
        fallback=next((m for m in (large,small) if m!=preferred and m in allowed),None)
        cap_type=None
        active_caps=[(v,k) for v,k in ((max_cost_usd,'request'),(monthly_budget_usd,'monthly')) if v is not None]
        if active_caps: cap_type=min(active_caps)[1]
        return RoutingDecision(preferred,reason,complexity,costs[preferred],fallback,strategy,it,ot,cap_type)

    def models(self):
        return [{'name':m,'tier':tier,'capability_rank':rank,'input_price_per_million':p.input_per_million,'output_price_per_million':p.output_per_million,'pricing_version':p.version} for m,tier,rank in [(self.cfg.small_model,'small',1),(self.cfg.large_model,'large',3)] for p in [self.costs.prices[m]]]


class PinnedModelRouter(ModelRouter):
    """Always selects one configured model (used by side-by-side comparison), still enforcing budgets."""
    def __init__(self, model: str):
        super().__init__(); self.model=model

    def choose(self, query: str, quality: str='balanced', max_cost_usd: float|None=None,
               failed_models: set[str]|None=None, strategy='rules',
               monthly_budget_usd:float|None=None) -> RoutingDecision:
        if self.model in (failed_models or set()):
            raise RuntimeError(f'Pinned model {self.model} failed')
        complexity=self.classifier.classify(query)
        it=estimate_tokens(query); ot=self.cfg.estimated_output_tokens
        cost=self.costs.estimate(self.model,it,ot)
        if max_cost_usd is not None and cost>max_cost_usd: raise BudgetExceededError('request',max_cost_usd,cost)
        if monthly_budget_usd is not None and cost>monthly_budget_usd: raise BudgetExceededError('monthly',monthly_budget_usd,cost)
        return RoutingDecision(self.model,'Model pinned for side-by-side comparison',complexity,cost,None,
                               'comparison',it,ot,None)
