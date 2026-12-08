"""Concurrency-safe tenant/month budget holds backed by SQL conditional updates.

Existing-reservation transitions lock/claim the reservation row first and update
its aggregate account second. All transitions use that order inside one transaction.
SQLite serializes writers at database level; PostgreSQL uses row-level locks.
"""
from __future__ import annotations
import math
import uuid
from datetime import datetime, timezone, timedelta
from sqlalchemy import select, func, update, literal, or_, case
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.dialects.postgresql import insert as pg_insert
from app.config import get_settings
from app.database.connection import session_factory
from app.database.models import RequestEvent, TenantBudgetAccount, BudgetReservation
from app.core.exceptions import BudgetExceededError
from app.monitoring.metrics import EXPIRED_BUDGET_RESERVATIONS

_EPSILON=1e-12

class _RollbackTransition(Exception):
    """Abort a transaction after a reservation claim when the account update fails."""

class BudgetLedgerInvariantError(RuntimeError):
    """Raised instead of committing a reservation/account state mismatch."""

class BudgetLedger:
    @staticmethod
    def current_period(now:datetime|None=None)->str:
        now=now or datetime.now(timezone.utc)
        return f'{now.year:04d}-{now.month:02d}'

    @staticmethod
    def _amount(value:float,name:str)->float:
        amount=float(value)
        if not math.isfinite(amount) or amount<0:
            raise ValueError(f'{name} must be finite and nonnegative')
        return amount

    async def _ensure_account(self,tenant:str,period:str)->None:
        async with session_factory()() as session:
            async with session.begin():
                engine=session.bind; dialect=engine.dialect.name
                if dialect not in {'sqlite','postgresql'}:
                    raise RuntimeError(f'Atomic budget ledger does not support database dialect {dialect!r}')
                start=datetime.strptime(period+'-01','%Y-%m-%d').replace(tzinfo=timezone.utc)
                end=start.replace(year=start.year+1,month=1) if start.month==12 else start.replace(month=start.month+1)
                historic=select(func.coalesce(func.sum(RequestEvent.estimated_cost_usd),0.0)).where(
                    RequestEvent.tenant_id==tenant,RequestEvent.timestamp>=start,RequestEvent.timestamp<end).scalar_subquery()
                values=select(literal(tenant),literal(period),historic,literal(0.0))
                stmt=(sqlite_insert(TenantBudgetAccount) if dialect=='sqlite' else pg_insert(TenantBudgetAccount))
                await session.execute(stmt.from_select(['tenant_id','period','spent_usd','reserved_usd'],values)
                                     .on_conflict_do_nothing(index_elements=['tenant_id','period']))

    async def _expire_stale(self,now:datetime|None=None)->int:
        """Expire stale leases exactly once; claim reservation before its account."""
        now=now or datetime.now(timezone.utc)
        async with session_factory()() as session:
            ids=(await session.execute(select(BudgetReservation.id).where(
                BudgetReservation.status=='reserved',BudgetReservation.expires_at.is_not(None),
                BudgetReservation.expires_at<now).order_by(
                    BudgetReservation.tenant_id,BudgetReservation.period,BudgetReservation.id))).scalars().all()
        expired=0
        for reservation_id in ids:
            try:
                async with session_factory()() as session:
                    async with session.begin():
                        claimed=await session.execute(update(BudgetReservation).where(
                            BudgetReservation.id==reservation_id,BudgetReservation.status=='reserved',
                            BudgetReservation.expires_at.is_not(None),BudgetReservation.expires_at<now
                        ).values(status='expired',reconciled_at=now).returning(
                            BudgetReservation.tenant_id,BudgetReservation.period,BudgetReservation.reserved_usd))
                        row=claimed.first()
                        if row is None: continue
                        tenant,period,amount=row
                        account=await session.execute(update(TenantBudgetAccount).where(
                            TenantBudgetAccount.tenant_id==tenant,TenantBudgetAccount.period==period,
                            TenantBudgetAccount.reserved_usd+_EPSILON>=amount
                        ).values(reserved_usd=case(
                            (TenantBudgetAccount.reserved_usd-amount<0,0.0),
                            else_=TenantBudgetAccount.reserved_usd-amount),updated_at=now))
                        if account.rowcount!=1:
                            raise BudgetLedgerInvariantError('Expired reservation had no matching aggregate account hold')
                        expired+=1
            except Exception:
                # Any account invariant failure rolls back the reservation status too.
                raise
        if expired:
            EXPIRED_BUDGET_RESERVATIONS.inc(expired)
        return expired

    async def available(self,tenant:str,cap:float|None,period:str|None=None)->float|None:
        if cap is None:return None
        cap=self._amount(cap,'cap'); period=period or self.current_period()
        await self._ensure_account(tenant,period); await self._expire_stale()
        async with session_factory()() as session:
            account=await session.get(TenantBudgetAccount,(tenant,period))
            return max(0.0,cap-float(account.spent_usd)-float(account.reserved_usd))

    async def reserve(self,tenant:str,amount:float,cap:float|None,period:str|None=None)->str|None:
        """Atomically reserve spend; uncapped requests do not create ledger holds."""
        if cap is None:return None
        amount=self._amount(amount,'reservation amount'); cap=self._amount(cap,'cap')
        period=period or self.current_period(); await self._ensure_account(tenant,period); await self._expire_stale()
        reservation_id=str(uuid.uuid4()); now=datetime.now(timezone.utc)
        lease=max(300.0,2*float(get_settings().request_timeout_seconds)+120.0)
        expires_at=now+timedelta(seconds=lease)
        async with session_factory()() as session:
            async with session.begin():
                result=await session.execute(update(TenantBudgetAccount).where(
                    TenantBudgetAccount.tenant_id==tenant,TenantBudgetAccount.period==period,
                    TenantBudgetAccount.spent_usd+TenantBudgetAccount.reserved_usd+amount<=cap+_EPSILON
                ).values(reserved_usd=TenantBudgetAccount.reserved_usd+amount,updated_at=now))
                if result.rowcount!=1: raise BudgetExceededError('monthly',cap,amount)
                session.add(BudgetReservation(id=reservation_id,tenant_id=tenant,period=period,
                    reserved_usd=amount,status='reserved',expires_at=expires_at))
        return reservation_id

    async def increase(self,reservation_id:str|None,additional:float,cap:float|None)->bool:
        """Atomically top up only a still-active lease; failed cap checks roll back the claim."""
        if reservation_id is None or additional<=0:return True
        if cap is None:return True
        additional=self._amount(additional,'reservation increase'); cap=self._amount(cap,'cap')
        now=datetime.now(timezone.utc)
        try:
            async with session_factory()() as session:
                async with session.begin():
                    claimed=await session.execute(update(BudgetReservation).where(
                        BudgetReservation.id==reservation_id,BudgetReservation.status=='reserved',
                        or_(BudgetReservation.expires_at.is_(None),BudgetReservation.expires_at>now)
                    ).values(reserved_usd=BudgetReservation.reserved_usd+additional).returning(
                        BudgetReservation.tenant_id,BudgetReservation.period))
                    row=claimed.first()
                    if row is None:return False
                    tenant,period=row
                    account=await session.execute(update(TenantBudgetAccount).where(
                        TenantBudgetAccount.tenant_id==tenant,TenantBudgetAccount.period==period,
                        TenantBudgetAccount.spent_usd+TenantBudgetAccount.reserved_usd+additional<=cap+_EPSILON
                    ).values(reserved_usd=TenantBudgetAccount.reserved_usd+additional,updated_at=now))
                    if account.rowcount!=1: raise _RollbackTransition()
        except _RollbackTransition:
            return False
        return True

    async def reconcile(self,reservation_id:str|None,final_estimated_cost:float=0.0)->bool:
        """Reconcile once; expired reservations cannot later be charged as active."""
        if reservation_id is None:return False
        final_estimated_cost=self._amount(final_estimated_cost,'final estimated cost')
        now=datetime.now(timezone.utc)
        async with session_factory()() as session:
            async with session.begin():
                claimed=await session.execute(update(BudgetReservation).where(
                    BudgetReservation.id==reservation_id,BudgetReservation.status=='reserved',
                    or_(BudgetReservation.expires_at.is_(None),BudgetReservation.expires_at>now)
                ).values(status='reconciled',final_estimated_cost_usd=final_estimated_cost,
                         reconciled_at=now).returning(
                    BudgetReservation.tenant_id,BudgetReservation.period,BudgetReservation.reserved_usd))
                row=claimed.first()
                if row is None:return False
                tenant,period,amount=row
                account=await session.execute(update(TenantBudgetAccount).where(
                    TenantBudgetAccount.tenant_id==tenant,TenantBudgetAccount.period==period,
                    TenantBudgetAccount.reserved_usd+_EPSILON>=amount
                ).values(reserved_usd=case(
                    (TenantBudgetAccount.reserved_usd-amount<0,0.0),
                    else_=TenantBudgetAccount.reserved_usd-amount),
                    spent_usd=TenantBudgetAccount.spent_usd+final_estimated_cost,updated_at=now))
                if account.rowcount!=1:
                    raise BudgetLedgerInvariantError('Reconciled reservation had no matching aggregate account hold')
        return True

    async def stats(self,tenant:str,period:str|None=None)->dict:
        period=period or self.current_period()
        from app.services.budget_policy import BudgetPolicy
        cap=await BudgetPolicy().monthly_cap(tenant)
        if cap is not None:
            await self._ensure_account(tenant,period); await self._expire_stale()
        async with session_factory()() as session:
            account=await session.get(TenantBudgetAccount,(tenant,period))
            rows=(await session.execute(select(BudgetReservation.status,func.count(BudgetReservation.id),
                func.coalesce(func.sum(BudgetReservation.reserved_usd),0.0)).where(
                BudgetReservation.tenant_id==tenant,BudgetReservation.period==period
            ).group_by(BudgetReservation.status))).all()
        states={status:{'count':int(count),'reserved_usd':float(amount)} for status,count,amount in rows}
        outstanding=states.get('reserved',{'count':0,'reserved_usd':0.0})
        expired=states.get('expired',{'count':0,'reserved_usd':0.0})
        return {'period':period,'spent_estimated_usd':float(account.spent_usd) if account else 0.0,
            'outstanding_reserved_usd':float(account.reserved_usd) if account else 0.0,
            'outstanding_reservations':outstanding['count'],'expired_reservations':expired['count'],
            'expired_reserved_usd':expired['reserved_usd'],
            'available_usd':None if cap is None or account is None else max(0.0,float(cap)-account.spent_usd-account.reserved_usd)}
