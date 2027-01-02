import asyncio
from datetime import datetime, timezone, timedelta
import pytest
from sqlalchemy import select, update
from app.services.budget_ledger import BudgetLedger
from app.database.connection import session_factory
from app.database.models import TenantBudgetAccount, BudgetReservation

@pytest.mark.asyncio
async def test_concurrent_reservations_never_exceed_monthly_cap():
    ledger=BudgetLedger(); cap=0.01; amount=0.002
    async def attempt(_):
        try: return await ledger.reserve('reserve-race',amount,cap,period='2099-01')
        except Exception as exc: return exc
    results=await asyncio.gather(*(attempt(i) for i in range(24)))
    reserved=[item for item in results if isinstance(item,str)]
    assert len(reserved)==5
    assert await ledger.available('reserve-race',cap,period='2099-01') <= 1e-12
    async with session_factory()() as session:
        account=await session.get(TenantBudgetAccount,('reserve-race','2099-01'))
        assert account.spent_usd==pytest.approx(0)
        assert account.reserved_usd==pytest.approx(cap)

@pytest.mark.asyncio
async def test_success_reconciliation_commits_estimate_and_releases_hold_once():
    ledger=BudgetLedger(); reservation=await ledger.reserve('reconcile',0.04,0.10,period='2099-02')
    await ledger.reconcile(reservation,0.025)
    await ledger.reconcile(reservation,0.025)
    assert await ledger.available('reconcile',0.10,period='2099-02')==pytest.approx(0.075)
    async with session_factory()() as session:
        row=await session.get(BudgetReservation,reservation)
        account=await session.get(TenantBudgetAccount,('reconcile','2099-02'))
        assert row.status=='reconciled' and row.final_estimated_cost_usd==pytest.approx(0.025)
        assert account.spent_usd==pytest.approx(0.025) and account.reserved_usd==pytest.approx(0)

@pytest.mark.asyncio
async def test_failed_request_releases_full_reservation_without_spend():
    ledger=BudgetLedger(); reservation=await ledger.reserve('release-failure',0.03,0.05,period='2099-03')
    await ledger.reconcile(reservation,0.0)
    assert await ledger.available('release-failure',0.05,period='2099-03')==pytest.approx(0.05)

@pytest.mark.asyncio
async def test_fallback_budget_topup_is_atomic_and_failure_can_release():
    ledger=BudgetLedger(); reservation=await ledger.reserve('fallback-hold',0.02,0.05,period='2099-04')
    assert await ledger.increase(reservation,0.02,0.05)
    assert await ledger.available('fallback-hold',0.05,period='2099-04')==pytest.approx(0.01)
    await ledger.reconcile(reservation,0.0)
    assert await ledger.available('fallback-hold',0.05,period='2099-04')==pytest.approx(0.05)

@pytest.mark.asyncio
async def test_expired_abandoned_hold_is_reclaimed_on_next_read():
    ledger=BudgetLedger(); reservation=await ledger.reserve('stale-hold',0.03,0.05,period='2099-05')
    async with session_factory()() as session:
        async with session.begin():
            await session.execute(update(BudgetReservation).where(BudgetReservation.id==reservation).values(expires_at=datetime.now(timezone.utc)-timedelta(seconds=1)))
    assert await ledger.available('stale-hold',0.05,period='2099-05')==pytest.approx(0.05)
    async with session_factory()() as session:
        row=await session.get(BudgetReservation,reservation)
        assert row.status=='expired'

@pytest.mark.asyncio
async def test_concurrent_topups_never_exceed_cap_and_rejected_claims_roll_back():
    ledger=BudgetLedger(); cap=.05
    reservation=await ledger.reserve('topup-race',.03,cap,period='2099-06')
    results=await asyncio.gather(*(ledger.increase(reservation,.02,cap) for _ in range(6)))
    assert sum(results)==1
    assert await ledger.available('topup-race',cap,period='2099-06')==pytest.approx(0)
    async with session_factory()() as session:
        account=await session.get(TenantBudgetAccount,('topup-race','2099-06'))
        row=await session.get(BudgetReservation,reservation)
        assert row.reserved_usd==pytest.approx(.05)
        assert account.reserved_usd==pytest.approx(.05)

@pytest.mark.asyncio
async def test_concurrent_topup_and_reconcile_leave_no_stranded_hold():
    ledger=BudgetLedger(); cap=.1; tenant='topup-reconcile-race'
    reservation=await ledger.reserve(tenant,.02,cap,period='2099-07')
    topup,reconciled=await asyncio.gather(ledger.increase(reservation,.02,cap),ledger.reconcile(reservation,.015))
    assert reconciled is True
    assert topup in {True,False}
    assert await ledger.available(tenant,cap,period='2099-07')==pytest.approx(.085)
    async with session_factory()() as session:
        account=await session.get(TenantBudgetAccount,(tenant,'2099-07'))
        row=await session.get(BudgetReservation,reservation)
        assert row.status=='reconciled' and row.final_estimated_cost_usd==pytest.approx(.015)
        assert row.reserved_usd==pytest.approx(.02) or row.reserved_usd==pytest.approx(.04)
        assert account.reserved_usd==pytest.approx(0) and account.spent_usd==pytest.approx(.015)

@pytest.mark.asyncio
async def test_concurrent_duplicate_reconciliation_charges_exactly_once():
    ledger=BudgetLedger(); tenant='duplicate-reconcile-race'; cap=.1
    reservation=await ledger.reserve(tenant,.03,cap,period='2099-08')
    outcomes=await asyncio.gather(ledger.reconcile(reservation,.011),ledger.reconcile(reservation,.022))
    assert sum(outcomes)==1
    async with session_factory()() as session:
        account=await session.get(TenantBudgetAccount,(tenant,'2099-08'))
        row=await session.get(BudgetReservation,reservation)
        assert row.status=='reconciled'
        assert account.spent_usd==pytest.approx(row.final_estimated_cost_usd)
        assert row.final_estimated_cost_usd==pytest.approx(.011) or row.final_estimated_cost_usd==pytest.approx(.022)
        assert account.reserved_usd==pytest.approx(0)

@pytest.mark.asyncio
async def test_expired_hold_cannot_be_topped_up_or_reconciled_after_sweep():
    ledger=BudgetLedger(); tenant='expired-race'; cap=.05; period='2099-09'
    reservation=await ledger.reserve(tenant,.03,cap,period=period)
    async with session_factory()() as session:
        async with session.begin():
            await session.execute(update(BudgetReservation).where(BudgetReservation.id==reservation)
                .values(expires_at=datetime.now(timezone.utc)-timedelta(seconds=1)))
    outcomes=await asyncio.gather(ledger.increase(reservation,.01,cap),ledger.reconcile(reservation,.02),
                                  ledger.available(tenant,cap,period=period))
    assert outcomes[0] is False and outcomes[1] is False
    assert outcomes[2]==pytest.approx(cap)
    async with session_factory()() as session:
        account=await session.get(TenantBudgetAccount,(tenant,period))
        row=await session.get(BudgetReservation,reservation)
        assert row.status=='expired' and account.spent_usd==pytest.approx(0)
        assert account.reserved_usd==pytest.approx(0)
