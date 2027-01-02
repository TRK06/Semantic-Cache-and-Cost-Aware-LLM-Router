"""BudgetPolicy: deployment defaults, tenant overrides and input validation."""
import math
import pytest
from app.config import get_settings
from app.services.budget_policy import BudgetPolicy


async def test_tenant_without_override_uses_deployment_default():
    policy=BudgetPolicy()
    config=await policy.get_config('fresh-tenant')
    assert config['source']=='deployment_default' and config['budget_enabled'] is True
    assert config['monthly_budget_usd']==get_settings().monthly_budget_usd
    assert await policy.monthly_cap('fresh-tenant')==get_settings().monthly_budget_usd
    assert await policy.request_cap('fresh-tenant') is None


async def test_override_sets_monthly_and_per_request_caps():
    policy=BudgetPolicy()
    config=await policy.update_config('acme',budget_enabled=True,monthly_budget_usd=12.5,max_cost_usd_per_request=0.02)
    assert config['source']=='tenant_override'
    assert await policy.monthly_cap('acme')==12.5 and await policy.request_cap('acme')==0.02


async def test_disabled_budget_removes_monthly_cap_but_keeps_other_tenants_unchanged():
    policy=BudgetPolicy()
    await policy.update_config('no-cap',budget_enabled=False,monthly_budget_usd=5,max_cost_usd_per_request=None)
    assert await policy.monthly_cap('no-cap') is None
    assert await policy.monthly_cap('someone-else')==get_settings().monthly_budget_usd


async def test_enabled_override_without_amount_falls_back_to_default_cap():
    policy=BudgetPolicy()
    await policy.update_config('partial',budget_enabled=True,monthly_budget_usd=None,max_cost_usd_per_request=None)
    assert await policy.monthly_cap('partial')==get_settings().monthly_budget_usd


@pytest.mark.parametrize('monthly,per_request',[(-1,None),(math.inf,None),(math.nan,None),(None,0),(None,-0.5)])
async def test_invalid_amounts_are_rejected(monthly,per_request):
    with pytest.raises(ValueError):
        await BudgetPolicy().update_config('bad',budget_enabled=True,monthly_budget_usd=monthly,max_cost_usd_per_request=per_request)
