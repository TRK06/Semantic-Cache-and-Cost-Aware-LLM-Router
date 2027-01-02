import os
import pytest_asyncio
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from sqlalchemy.pool import NullPool

# Unit and API tests explicitly select hashing; real-model calibration is separately gated.
os.environ['EMBEDDING_PROVIDER']='hash'

@pytest_asyncio.fixture(autouse=True)
async def initialized_test_database(tmp_path, monkeypatch):
    """Give every test a clean async DB schema and non-pooled loop-safe connections."""
    import app.database.connection as connection
    from app.database.models import Base

    engine=create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'test.sqlite3'}",
                               poolclass=NullPool,connect_args={"timeout":30})
    sessions=async_sessionmaker(engine,expire_on_commit=False,class_=AsyncSession)
    monkeypatch.setattr(connection,'_engine',engine)
    monkeypatch.setattr(connection,'_sessions',sessions)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield engine
    await engine.dispose()


def pytest_collection_modifyitems(config, items):
    """Mark tests by folder so `pytest -m unit` / `pytest -m integration` select a layer."""
    import pytest
    for item in items:
        parts=item.path.parts
        if 'unit' in parts:
            item.add_marker(pytest.mark.unit)
        elif 'integration' in parts:
            item.add_marker(pytest.mark.integration)
