from fastapi import APIRouter

from app.api.v1.health import router as health_router
from app.modules.conversations.routes import router as conversations_router
from app.modules.documents.routes import router as documents_router
from app.modules.identity.router import router as identity_router
from app.modules.rag.indexing.routes import router as indexing_router
from app.modules.rag.indexing.run_routes import router as indexing_runs_router
from app.modules.rag.retrieval.routes import router as retrieval_router

api_router = APIRouter()

api_router.include_router(health_router)
api_router.include_router(identity_router)
api_router.include_router(documents_router)
api_router.include_router(indexing_router)
api_router.include_router(indexing_runs_router)
api_router.include_router(retrieval_router)
api_router.include_router(conversations_router)
