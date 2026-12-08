"""Optional real PostgreSQL ledger races.

Set POSTGRES_TEST_DATABASE_URL to a dedicated disposable test database. Tests
create/drop a uniquely named schema and never alter the database's public schema.
"""
import asyncio
import os
import uuid
import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from app.database.models import Base, TenantBudgetAccount, BudgetReservation
from app.services.budget_ledger import BudgetLedger
import app.database.connection as connection

POSTGRES_URL=os.getenv('POSTGRES_TEST_DATABASE_URL')
pytestmark=pytest.mark.skipif(not POSTGRES_URL,reason='Set POSTGRES_TEST_DATABASE_URL to run real PostgreSQL budget tests')

@pytest_asyncio.fixture
async def postgres_ledger_database(monkeypatch):
    schema='budget_test_'+uuid.uuid4().hex
    admin=create_async_engine(POSTGRES_URL,pool_pre_ping=True)
    async with admin.begin() as conn:
        await conn.exec_driver_sql(f'CREATE SCHEMA "{schema}"')
    engine=create_async_engine(POSTGRES_URL,pool_pre_ping=True,
        connect_args={'server_settings':{'search_path':schema}})
    sessions=async_sessionmaker(engine,expire_on_commit=False,class_=AsyncSession)
    monkeypatch.setattr(connection,'_engine',engine)
    monkeypatch.setattr(connection,'_sessions',sessions)
    try:
        async with engine.begin() as conn: await conn.run_sync(Base.metadata.create_all)
        yield sessions
    finally:
        await engine.dispose()
        async with admin.begin() as conn: await conn.exec_driver_sql(f'DROP SCHEMA "{schema}" CASCADE')
        await admin.dispose()

@pytest.mark.asyncio
async def test_postgres_concurrent_reservations_respect_cap(postgres_ledger_database):
    ledger=BudgetLedger(); cap=.01; tenant='pg-reserve-race'
    async def reserve_one(_):
        try:return await ledger.reserve(tenant,.002,cap,period='2099-01')
        except Exception as exc:return exc
    results=await asyncio.gather(*(reserve_one(i) for i in range(24)))
    ids=[result for result in results if isinstance(result,str)]
    assert len(ids)==5
    async with postgres_ledger_database() as session:
        account=await session.get(TenantBudgetAccount,(tenant,'2099-01'))
        assert account.reserved_usd==pytest.approx(cap)
        assert account.spent_usd==pytest.approx(0)

@pytest.mark.asyncio
async def test_postgres_topup_and_duplicate_reconcile_are_serialized(postgres_ledger_database):
    ledger=BudgetLedger(); tenant='pg-topup-reconcile'; cap=.1
    reservation=await ledger.reserve(tenant,.02,cap,period='2099-02')
    topup,reconcile_a,reconcile_b=await asyncio.gather(
        ledger.increase(reservation,.02,cap),ledger.reconcile(reservation,.015),ledger.reconcile(reservation,.025))
    assert sum((reconcile_a,reconcile_b))==1
    assert topup in {True,False}
    async with postgres_ledger_database() as session:
        row=await session.get(BudgetReservation,reservation)
        account=await session.get(TenantBudgetAccount,(tenant,'2099-02'))
        assert row.status=='reconciled'
        assert row.final_estimated_cost_usd==pytest.approx(.015) or row.final_estimated_cost_usd==pytest.approx(.025)
        assert account.reserved_usd==pytest.approx(0)
        assert account.spent_usd==pytest.approx(row.final_estimated_cost_usd)
