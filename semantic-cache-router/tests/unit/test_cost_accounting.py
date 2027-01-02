from types import SimpleNamespace
import pytest
from app.config import get_settings
from app.llm.cost_calculator import CostCalculator, UnknownModelPriceError
from app.llm.provider import OpenAICompatibleProvider
from app.llm.token_counter import estimate_tokens


def test_unknown_model_never_receives_zero_price():
    with pytest.raises(UnknownModelPriceError):
        CostCalculator().estimate('totally-unknown-model',100,100)


def test_provider_reported_dated_model_alias_uses_requested_configured_price():
    cfg=get_settings(); costs=CostCalculator()
    exact=costs.estimate(cfg.small_model,1000,500)
    alias=costs.estimate(cfg.small_model+'-2026-01-01',1000,500,requested_model=cfg.small_model)
    assert alias==exact and costs.pricing_version(cfg.small_model+'-2026-01-01',cfg.small_model)==cfg.pricing_version


def test_explicit_provider_alias_preserves_pricing_rule_and_version(monkeypatch):
    import app.llm.cost_calculator as cost_module
    base=get_settings()
    cfg=base.model_copy(update={'model_price_aliases':{'vendor-chat-2026':'gpt-4o-mini'}})
    monkeypatch.setattr(cost_module,'get_settings',lambda:cfg)
    costs=CostCalculator()
    resolved=costs.estimate_with_provenance('vendor-chat-2026',1000,500,requested_model='gpt-4o-mini')
    assert resolved['pricing_rule']=='configured_provider_alias'
    assert resolved['pricing_version']==cfg.pricing_version
    assert resolved['estimated_cost_usd']==pytest.approx(costs.estimate('gpt-4o-mini',1000,500))


def test_unknown_provider_identifier_uses_conservative_configured_rates_only_when_explicitly_requested():
    costs=CostCalculator()
    with pytest.raises(UnknownModelPriceError): costs.estimate('unlisted-vendor-model',150,100)
    result=costs.estimate_with_provenance('unlisted-vendor-model',150,100,
        requested_model=get_settings().small_model,conservative_unknown=True)
    assert result['pricing_rule']=='conservative_max_configured_rates_unknown_provider_model'
    assert result['estimated_cost_usd']==pytest.approx(costs.conservative_estimate(150,100))
    assert result['estimated_cost_usd']>0


def test_openai_usage_parser_distinguishes_partial_usage_and_actual_cost():
    usage={'prompt_tokens':'21','completion_tokens':None,'cost_usd':'0.00017'}
    assert OpenAICompatibleProvider._nonnegative_int(usage['prompt_tokens'])==21
    assert OpenAICompatibleProvider._nonnegative_int(usage['completion_tokens']) is None
    assert OpenAICompatibleProvider._reported_cost({'usage':usage},usage)==pytest.approx(0.00017)
    assert OpenAICompatibleProvider._reported_cost({'usage':{}},{}) is None

@pytest.mark.asyncio
async def test_missing_provider_usage_is_estimated_and_not_reported_as_actual(monkeypatch):
    import app.llm.provider as provider_module
    cfg=SimpleNamespace(llm_api_key='test-key-not-real',llm_api_base='https://example.invalid/v1',request_timeout_seconds=3,
                        estimated_output_tokens=80,llm_temperature=0.0)
    monkeypatch.setattr(provider_module,'get_settings',lambda:cfg)
    class Response:
        status_code=200
        def raise_for_status(self): pass
        def json(self): return {'model':'gpt-4o-mini-2026-01-01','choices':[{'message':{'content':'A response'}}]}
    class Client:
        def __init__(self,**kwargs): pass
        async def __aenter__(self): return self
        async def __aexit__(self,*args): pass
        async def post(self,*args,**kwargs): return Response()
    monkeypatch.setattr(provider_module.httpx,'AsyncClient',Client)
    result=await OpenAICompatibleProvider().generate('A question',get_settings().small_model)
    assert result.model=='gpt-4o-mini-2026-01-01'
    assert result.requested_model==get_settings().small_model
    assert result.input_tokens==estimate_tokens('A question',result.model)
    assert result.output_tokens==estimate_tokens('A response',result.model)
    assert result.usage_source=='estimated' and result.actual_cost_usd is None
