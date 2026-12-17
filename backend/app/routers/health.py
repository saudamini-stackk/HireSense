from fastapi import APIRouter

router = APIRouter(prefix="/api", tags=["health"])


@router.get("/health")
def health_check():
    """Phase 5 readiness endpoint."""
    return {
        "status": "ok",
        "service": "HireSense API",
        "phase": 5,
    }
