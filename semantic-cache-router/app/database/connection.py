from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from app.config import get_settings

_engine=None; _sessions=None

def configure_database():
    global _engine, _sessions
    if _engine is None:
        url=get_settings().database_url
        options={'pool_pre_ping':True}
        if url.startswith('sqlite+'):
            options['connect_args']={'timeout':30}
        _engine=create_async_engine(url, **options)
        _sessions=async_sessionmaker(_engine, expire_on_commit=False, class_=AsyncSession)
    return _engine

def session_factory():
    configure_database(); return _sessions

_REQUEST_EVENT_ADDITIONS={
    'provider':'VARCHAR(64)',
    'query_preview':'VARCHAR(500)',
    'pricing_version':'VARCHAR(64)',
    'pricing_rule':'VARCHAR(96)',
    'usage_source':'VARCHAR(32)',
    'cache_entry_id':'VARCHAR(64)',
    'similarity':'FLOAT',
    'semantic_validation_score':'FLOAT',
    'conversation_id':'VARCHAR(36)',
}

async def _ensure_request_event_columns(engine):
    """Additive local/deployment safety for existing databases.

    create_all never alters an existing table. These additions are nullable and
    idempotent, so a previously created SQLite or PostgreSQL database can start
    the upgraded application without losing telemetry. Alembic remains the
    canonical migration path for managed deployments.
    """
    from sqlalchemy import inspect, text
    async with engine.begin() as conn:
        def missing_columns(sync_conn):
            inspector=inspect(sync_conn)
            if 'request_events' not in inspector.get_table_names():
                return []
            present={column['name'] for column in inspector.get_columns('request_events')}
            return [(name,ddl) for name,ddl in _REQUEST_EVENT_ADDITIONS.items() if name not in present]
        for name,ddl in await conn.run_sync(missing_columns):
            await conn.execute(text(f'ALTER TABLE request_events ADD COLUMN {name} {ddl}'))
        try:
            await conn.execute(text('CREATE INDEX IF NOT EXISTS ix_request_events_provider ON request_events (provider)'))
            await conn.execute(text('CREATE INDEX IF NOT EXISTS ix_request_events_conversation_id ON request_events (conversation_id)'))
        except Exception:
            pass

async def init_database():
    from app.database.models import Base
    engine=configure_database()
    async with engine.begin() as conn: await conn.run_sync(Base.metadata.create_all)
    await _ensure_request_event_columns(engine)

async def close_database():
    if _engine is not None: await _engine.dispose()
