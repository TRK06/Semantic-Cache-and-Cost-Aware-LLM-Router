"""Tenant-scoped budget policy.

The deployment defaults in Settings remain the fallback. A tenant row can
disable the monthly cap or override the monthly/per-request limits through the
secure backend endpoint. The query service and ledger both read through this
module so the UI and the enforced policy cannot drift.
"""
from __future__ import annotations
import math
from app.config import get_settings
from app.database.connection import session_factory
from app.database.models import TenantBudgetConfig

class BudgetPolicy:
    @staticmethod
    def _clean(value):
        if value is None:
            return None
        value=float(value)
        if not math.isfinite(value) or value<0:
            raise ValueError('Budget values must be finite and nonnegative')
        return value

    async def get_config(self, tenant:str) -> dict:
        cfg=get_settings()
        async with session_factory()() as session:
            row=await session.get(TenantBudgetConfig,tenant)
        if row is None:
            return {
                'tenant_id':tenant,
                'budget_enabled':True,
                'monthly_budget_usd':cfg.monthly_budget_usd,
                'max_cost_usd_per_request':None,
                'source':'deployment_default',
            }
        return {
            'tenant_id':tenant,
            'budget_enabled':bool(row.budget_enabled),
            'monthly_budget_usd':row.monthly_budget_usd,
            'max_cost_usd_per_request':row.max_cost_usd_per_request,
            'source':'tenant_override',
        }

    async def monthly_cap(self, tenant:str) -> float | None:
        cfg=get_settings()
        async with session_factory()() as session:
            row=await session.get(TenantBudgetConfig,tenant)
        if row is None:
            return cfg.monthly_budget_usd
        if not row.budget_enabled:
            return None
        return row.monthly_budget_usd if row.monthly_budget_usd is not None else cfg.monthly_budget_usd

    async def request_cap(self, tenant:str) -> float | None:
        async with session_factory()() as session:
            row=await session.get(TenantBudgetConfig,tenant)
        return None if row is None else row.max_cost_usd_per_request

    async def update_config(self, tenant:str, *, budget_enabled:bool,
                            monthly_budget_usd:float|None,
                            max_cost_usd_per_request:float|None) -> dict:
        monthly=self._clean(monthly_budget_usd)
        per_request=self._clean(max_cost_usd_per_request)
        if per_request is not None and per_request<=0:
            raise ValueError('Per-request limit must be greater than zero')
        async with session_factory()() as session:
            row=await session.get(TenantBudgetConfig,tenant)
            if row is None:
                row=TenantBudgetConfig(tenant_id=tenant)
                session.add(row)
            row.budget_enabled=bool(budget_enabled)
            row.monthly_budget_usd=monthly
            row.max_cost_usd_per_request=per_request
            await session.commit()
        return await self.get_config(tenant)
