from app.routing.router import ModelRouter
from app.llm.cost_calculator import CostCalculator
from app.config import get_settings

def test_simple_query_routes_to_small_model():
 d=ModelRouter().choose('Hello there'); assert d.selected_model==get_settings().small_model and d.complexity=='simple'
def test_complex_query_routes_to_large_model():
 d=ModelRouter().choose('Compare and evaluate the trade-offs in a multi-step architecture; derive the recommendation.')
 assert d.selected_model==get_settings().large_model and d.complexity=='complex'
def test_high_quality_selects_large_model(): assert ModelRouter().choose('hello','high').selected_model==get_settings().large_model
def test_fallback_excludes_failed_model():
 r=ModelRouter(); d=r.choose('hello',failed_models={get_settings().small_model}); assert d.selected_model==get_settings().large_model
def test_explainable_reason_and_cost_cap():
 d=ModelRouter().choose('hello',max_cost_usd=.01); assert d.reason and d.estimated_cost_usd<=.01
def test_cost_formula():
 c=CostCalculator(); cfg=get_settings(); expected=(1000*c.prices[cfg.small_model].input_per_million+2000*c.prices[cfg.small_model].output_per_million)/1_000_000
 assert abs(c.estimate(cfg.small_model,1000,2000)-expected)<1e-12

def test_scoring_strategy_is_explainable_and_capability_aware():
 d=ModelRouter().choose('Design and compare a complex multi-step system','balanced',strategy='scoring')
 assert d.strategy=='scoring' and d.selected_model==get_settings().large_model and 'score' in d.reason

import pytest
from app.core.exceptions import BudgetExceededError
from app.llm.cost_calculator import estimate_tokens

@pytest.mark.parametrize('strategy',['rules','scoring'])
def test_budget_below_cheapest_rejects_without_selecting_over_budget(strategy):
 cfg=get_settings(); router=ModelRouter(); query='A short test query'
 it=estimate_tokens(query); ot=cfg.estimated_output_tokens
 cheapest=min(router.costs.estimate(m,it,ot) for m in (cfg.small_model,cfg.large_model))
 with pytest.raises(BudgetExceededError) as err:
  router.choose(query,'balanced',max_cost_usd=cheapest/2,strategy=strategy)
 assert err.value.budget_type=='request'

@pytest.mark.parametrize('strategy',['rules','scoring'])
def test_budget_between_model_costs_selects_only_affordable_model(strategy):
 cfg=get_settings(); router=ModelRouter(); query='A short test query'; it=estimate_tokens(query); ot=cfg.estimated_output_tokens
 small=router.costs.estimate(cfg.small_model,it,ot); large=router.costs.estimate(cfg.large_model,it,ot)
 assert small<large
 decision=router.choose(query,'balanced',max_cost_usd=(small+large)/2,strategy=strategy)
 assert decision.selected_model==cfg.small_model and decision.estimated_cost_usd<=((small+large)/2)
 assert decision.fallback_model is None

@pytest.mark.parametrize('strategy',['rules','scoring'])
def test_budget_above_both_models_allows_quality_and_complexity_routing(strategy):
 cfg=get_settings(); router=ModelRouter(); query='Compare these model routing designs and derive a recommendation'
 it=estimate_tokens(query); ot=cfg.estimated_output_tokens
 cap=max(router.costs.estimate(m,it,ot) for m in (cfg.small_model,cfg.large_model))*2
 decision=router.choose(query,'high',max_cost_usd=cap,strategy=strategy)
 assert decision.selected_model==cfg.large_model and decision.estimated_cost_usd<=cap

def test_monthly_budget_is_a_separate_hard_selection_gate():
 cfg=get_settings(); router=ModelRouter(); query='A short test query'; it=estimate_tokens(query); ot=cfg.estimated_output_tokens
 small=router.costs.estimate(cfg.small_model,it,ot)
 with pytest.raises(BudgetExceededError) as err:
  router.choose(query,'balanced',max_cost_usd=small*2,monthly_budget_usd=small/2)
 assert err.value.budget_type=='monthly'
 decision=router.choose(query,'balanced',max_cost_usd=small*2,monthly_budget_usd=small*1.1)
 assert decision.selected_model==cfg.small_model
