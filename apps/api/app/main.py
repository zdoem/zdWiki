from app import __version__
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
import logging

from app.config import settings
from app.api import (
    health_router,
    stats_router,
    knowledge_router,
    search_router,
    graph_router,
    loops_router,
    ask_router,
    sources_router,
    maintenance_router
)
from app.api.deps import get_repository, get_index_engine
from app.security import AccessMiddleware, token_records, protected, router as auth_router

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("zdwiki")

@asynccontextmanager
async def lifespan(app: FastAPI):
    token_records()
    app.state.ready = False
    logger.info("Initializing zdWiki backend...")
    repo = get_repository()
    index_engine = get_index_engine()
    res = index_engine.rebuild_index(repo)
    logger.info(f"Startup complete: indexed {res.get('indexed_count', 0)} knowledge objects.")
    app.state.ready = True
    if protected():
        from app.mcp.http import create_manager
        app.state.mcp = create_manager()
        async with app.state.mcp.run():
            yield
    else:
        yield
    app.state.ready = False
    logger.info("zdWiki backend shutting down.")

app = FastAPI(
    title="zdWiki API",
    description="Engineering Knowledge Operating System",
    version=__version__,
    lifespan=lifespan
)

# Enable CORS for Next.js frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(AccessMiddleware)
app.include_router(auth_router)

class RemoteMCP:
    async def __call__(self, scope, receive, send):
        await app.state.mcp.handle_request(scope, receive, send)

# ASGI routes accept both spellings without redirects that can drop Authorization.
from starlette.routing import Route
app.router.routes.extend([Route('/mcp', RemoteMCP(), methods=['GET', 'POST', 'DELETE']),
                          Route('/mcp/', RemoteMCP(), methods=['GET', 'POST', 'DELETE'])])

@app.get('/ready', include_in_schema=False)
def readiness():
    from fastapi.responses import JSONResponse
    ready = getattr(app.state, 'ready', False)
    return JSONResponse({'ready': ready}, status_code=200 if ready else 503)

from app.api.proposals import router as proposals_router
app.include_router(proposals_router, prefix="/api")

# Register API routers under /api
app.include_router(health_router, prefix="/api")
app.include_router(stats_router, prefix="/api")
app.include_router(knowledge_router, prefix="/api")
app.include_router(search_router, prefix="/api")
app.include_router(graph_router, prefix="/api")
app.include_router(loops_router, prefix="/api")
app.include_router(ask_router, prefix="/api")
app.include_router(sources_router, prefix="/api")
app.include_router(maintenance_router, prefix="/api")

@app.get("/")
def root():
    return {
        "app": "zdWiki v1",
        "status": "online",
        "docs": "/docs"
    }

@app.get("/health")
def root_health():
    return {
        "status": "healthy",
        "service": "zdWiki API",
        "version": __version__
    }

