from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.api.routes import router as api_router
from app.api.health import router as health_router
from app.cache.semantic_cache import SemanticCache
from app.services.query_service import QueryService
from app.services.conversation_service import ConversationService
from app.database.connection import init_database, close_database
from app.core.logging import configure_logging
from app.config import get_settings

@asynccontextmanager
async def lifespan(app:FastAPI):
    configure_logging(); await init_database()
    cache=SemanticCache(); await cache.connect()
    query_service=QueryService(cache=cache)
    app.state.query_service=query_service
    app.state.conversation_service=ConversationService(query_service=query_service)
    yield
    await cache.close(); await close_database()

def create_app():
    cfg=get_settings()
    app=FastAPI(title=cfg.app_name,version='1.0.0',description='Tenant-aware semantic caching and cost-aware LLM routing API.',lifespan=lifespan)
    allow_origin_regex=r'^https?://(localhost|127\.0\.0\.1|\[::1\])(:\d+)?$' if cfg.environment=='development' else None
    app.add_middleware(CORSMiddleware,allow_origins=['http://localhost:5173','http://127.0.0.1:5173','http://localhost:4173','http://127.0.0.1:4173'],allow_origin_regex=allow_origin_regex,allow_credentials=False,allow_methods=['GET','POST','PUT','PATCH','DELETE','OPTIONS'],allow_headers=['*'])
    app.include_router(api_router); app.include_router(health_router)
    return app
app=create_app()
