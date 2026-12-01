from __future__ import annotations

from functools import lru_cache

from fastapi import APIRouter, Depends, HTTPException

from app.ai.groq_provider import GroqProvider
from app.core.config import get_settings
from app.models.schemas import AuditRequest, AuditResponse
from app.services.audit_service import AuditService
from app.services.audit_store import AuditStore

router = APIRouter()


@lru_cache
def get_audit_service() -> AuditService:
    """One shared service. Tests replace this with app.dependency_overrides."""
    settings = get_settings()
    provider = GroqProvider(settings.groq_api_key, settings.groq_model, settings.llm_timeout) if settings.groq_api_key else None
    return AuditService(settings, AuditStore(settings.storage_dir), provider)


@router.get("/health")
async def health(service: AuditService = Depends(get_audit_service)) -> dict:
    return {"status": "ok", "llm_configured": service.llm_configured}


@router.post("/api/audits", response_model=AuditResponse)
async def create_audit(request: AuditRequest, service: AuditService = Depends(get_audit_service)) -> AuditResponse:
    return await service.run(request.url)


@router.get("/api/audits/{audit_id}", response_model=AuditResponse)
async def read_audit(audit_id: str, service: AuditService = Depends(get_audit_service)) -> AuditResponse:
    audit = service.get(audit_id)
    if audit is None:
        raise HTTPException(status_code=404, detail="Audit not found.")
    return audit
