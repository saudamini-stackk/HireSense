from fastapi import APIRouter

from app.core.config import IS_HOSTED

router = APIRouter(prefix="/api", tags=["health"])


@router.get("/health")
def health_check():
    """Readiness endpoint returning service health and safe runtime mode flags."""
    return {
        "status": "ok",
        "service": "HireSense API",
        "phase": 5,
        "hosted": IS_HOSTED,
        "demo_autofill_enabled": not IS_HOSTED,
    }
