import io
import mimetypes
import hashlib
from pathlib import Path
from datetime import datetime
from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field

from fastapi import APIRouter, Depends, UploadFile, File, Form, HTTPException, Body
from fastapi.responses import StreamingResponse

from app.models.knowledge import KnowledgeObject, KnowledgeType, ObjectSummary, LifecycleStatus
from app.models.source import SourceType
from app.core.repository import KnowledgeRepository, MarkdownKnowledgeRepository
from app.index.sqlite_engine import SQLiteIndexEngine
from app.ingestion.pipeline import IngestionPipeline
from starlette.concurrency import run_in_threadpool
from app.ingestion.ingestion_service import SourceIngestionService
from app.ingestion.parser_registry import ParserRegistry, NormalizedSourceDocument, ProvenanceLocator
from app.ingestion.compiler import KnowledgeCompiler, CompilerAction
from app.providers.base import BaseLLMProvider
from app.config import settings
from app.api.deps import get_repository, get_index_engine, get_llm_provider, get_search_engine

router = APIRouter(prefix="/sources", tags=["Sources & Ingestion"])

from app.models.proposal import ProposalObject
from app.core.proposals import ProposalRepository
ProposalResponse = ProposalObject

def get_ingestion_service(
    repo: KnowledgeRepository = Depends(get_repository),
    index_engine: SQLiteIndexEngine = Depends(get_index_engine)
) -> SourceIngestionService:
    return SourceIngestionService(repo, index_engine, settings.raw_dir)

def get_ingestion_pipeline(
    repo: KnowledgeRepository = Depends(get_repository),
    index_engine: SQLiteIndexEngine = Depends(get_index_engine)
) -> IngestionPipeline:
    return IngestionPipeline(repo, index_engine, settings.raw_dir)

def get_proposal_repository() -> ProposalRepository:
    return ProposalRepository(settings.knowledge_dir)

@router.get("", response_model=List[Dict[str, Any]])
def list_sources(repo: KnowledgeRepository = Depends(get_repository)):
    objs = repo.list_all(type_filter=KnowledgeType.SOURCE)
    results = []
    for o in objs:
        results.append({
            "id": o.id,
            "type": o.type.value,
            "title": o.title,
            "summary": o.summary,
            "domains": o.domains,
            "tags": o.tags,
            "status": o.status,
            "file_path": o.file_path,
            "source_type": getattr(o, "source_type", "markdown"),
            "original_filename": getattr(o, "original_filename", o.file_path),
            "mime_type": getattr(o, "mime_type", "text/markdown"),
            "size_bytes": getattr(o, "size_bytes", 0),
            "sha256": getattr(o, "sha256", ""),
            "ingested_at": getattr(o, "ingested_at", o.created_at),
            "parser": getattr(o, "parser", {"name": "Markdown", "version": "1.0.0", "status": "completed"}),
            "security": getattr(o, "security", {"secret_scan_status": "clean"}),
            "compilation": getattr(o, "compilation", {"status": "not_started"}),
            "knowledge_objects": getattr(o, "knowledge_objects", [])
        })
    return results

@router.post("/ingest", response_model=Dict[str, Any])
async def ingest_source(
    file: UploadFile = File(...),
    title: Optional[str] = Form(default=None),
    source_url: Optional[str] = Form(default=None),
    pipeline: IngestionPipeline = Depends(get_ingestion_pipeline)
):
    content_bytes = await file.read()
    if not content_bytes:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    
    try:
        result = await run_in_threadpool(pipeline.ingest_file,
            filename=file.filename or "uploaded_doc.txt",
            content_bytes=content_bytes,
            title=title,
            source_url=source_url
        )
        return result
    except ValueError as val_err:
        raise HTTPException(status_code=400, detail=str(val_err))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@router.post("/upload", response_model=Dict[str, Any])
async def upload_source(
    file: UploadFile = File(...),
    title: Optional[str] = Form(default=None),
    domain: Optional[str] = Form(default=None),
    source_tier: Optional[str] = Form(default="Tier A"),
    notes: Optional[str] = Form(default=None),
    pipeline: IngestionPipeline = Depends(get_ingestion_pipeline)
):
    content_bytes = await file.read()
    if not content_bytes:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    
    tags = ["source"]
    if domain:
        tags.append(domain)
        
    try:
        result = await run_in_threadpool(pipeline.ingest_file,
            filename=file.filename or "uploaded_doc.txt",
            content_bytes=content_bytes,
            title=title,
            tags=tags
        )
        return result
    except ValueError as val_err:
        raise HTTPException(status_code=400, detail=str(val_err))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@router.post("/text", response_model=Dict[str, Any])
async def ingest_text_source(
    payload: Dict[str, Any],
    pipeline: IngestionPipeline = Depends(get_ingestion_pipeline)
):
    title = payload.get("title")
    body = payload.get("body", "")
    source_type = payload.get("source_type", "markdown")
    tags = payload.get("tags", ["text", "source"])

    if not title:
        raise HTTPException(status_code=400, detail="Title is required")

    ext = ".md" if source_type == "markdown" else ".txt"
    content_bytes = body.encode("utf-8")

    try:
        # Use fallback filename format matching service expectation
        filename = f"pasted_text_{slugify(title)}{ext}"
        result = await run_in_threadpool(pipeline.ingest_file,
            filename=filename,
            content_bytes=content_bytes,
            title=title,
            tags=tags
        )
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@router.post("/{source_id}/compile", response_model=List[ProposalResponse])
def compile_source(source_id: str, mode: str = "deterministic", repo=Depends(get_repository),
                   llm_provider=Depends(get_llm_provider), prop_repo=Depends(get_proposal_repository),
                   search=Depends(get_search_engine), index=Depends(get_index_engine)):
    from app.application.compilation import CompileService
    from app.application.learning import WorkflowError
    try:
        return CompileService(repo,prop_repo,llm_provider,search,index).compile(source_id,mode)
    except WorkflowError as exc:
        raise HTTPException(exc.status, str(exc))

@router.get("/proposals", response_model=List[ProposalResponse])
def list_proposals(
    source_id: Optional[str] = None,
    prop_repo: ProposalRepository = Depends(get_proposal_repository)
):
    return prop_repo.list_all(source_id=source_id)

@router.post("/proposals/{id}/approve")
def approve_proposal(id: str, data: Dict[str,Any] = Body(default={"actor":"local-user","actor_kind":"human"}),
    repo=Depends(get_repository),index_engine=Depends(get_index_engine),prop_repo=Depends(get_proposal_repository)):
    from app.application.learning import LearningService, WorkflowError
    try:
        return LearningService(repo,index_engine,prop_repo).approve(id,data)
    except WorkflowError as exc:
        raise HTTPException(exc.status,str(exc))

@router.post("/proposals/{id}/reject")
def reject_proposal(id: str,repo=Depends(get_repository),index_engine=Depends(get_index_engine),prop_repo=Depends(get_proposal_repository)):
    from app.application.learning import LearningService, WorkflowError
    try:
        return LearningService(repo,index_engine,prop_repo).reject(id,{})
    except WorkflowError as exc:
        raise HTTPException(exc.status,str(exc))

@router.get("/{source_id}/download")
def download_original(
    source_id: str,
    repo: KnowledgeRepository = Depends(get_repository)
):
    source_obj = repo.get(source_id)
    if not source_obj or source_obj.type != KnowledgeType.SOURCE:
        raise HTTPException(status_code=404, detail="Source not found")

    # Safe file retrieval (prevents path traversal)
    raw_path_match = None
    for line in source_obj.body.splitlines():
        if "Raw Path" in line:
            raw_path_match = line.split("`")[1] if "`" in line else None

    if not raw_path_match:
        raise HTTPException(status_code=404, detail="No raw path metadata in source body")

    # Prevent traversal escape
    clean_path = Path(raw_path_match).relative_to("raw")
    full_path = settings.raw_dir / clean_path

    if not full_path.exists() or not full_path.is_file():
        raise HTTPException(status_code=404, detail=f"File not found on server at {full_path}")

    filename = source_obj.original_filename or full_path.name
    
    def iterfile():
        with open(full_path, mode="rb") as f:
            yield from f

    headers = {"Content-Disposition": f'attachment; filename="{filename}"'}
    mime, _ = mimetypes.guess_type(filename)
    mime = mime or "application/octet-stream"
    return StreamingResponse(iterfile(), media_type=mime, headers=headers)
