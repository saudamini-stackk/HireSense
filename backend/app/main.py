import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from app.core.config import (
    APP_NAME,
    CORS_ORIGINS,
    FRONTEND_DIST_DIR,
    validate_runtime_security,
)
from app.db.seed import seed_database
from app.routers.applications import router as applications_router
from app.routers.audit import router as audit_router
from app.routers.auth import router as auth_router
from app.routers.candidates import router as candidates_router
from app.routers.dashboard import router as dashboard_router
from app.routers.fairness import router as fairness_router
from app.routers.health import router as health_router
from app.routers.intake import router as intake_router
from app.routers.jobs import router as jobs_router
from app.routers.manual_review import router as manual_review_router
from app.routers.quality import router as quality_router
from app.services.scheduler_service import scheduler_loop


@asynccontextmanager
async def lifespan(_: FastAPI):
    validate_runtime_security()
    seed_database()
    scheduler_task = asyncio.create_task(scheduler_loop())
    try:
        yield
    finally:
        scheduler_task.cancel()
        try:
            await scheduler_task
        except asyncio.CancelledError:
            pass


app = FastAPI(title=APP_NAME, version="0.5.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health_router)
app.include_router(auth_router)
app.include_router(jobs_router)
app.include_router(applications_router)
app.include_router(intake_router)
app.include_router(candidates_router)
app.include_router(manual_review_router)
app.include_router(fairness_router)
app.include_router(audit_router)
app.include_router(dashboard_router)
app.include_router(quality_router)


# Prevent unmatched /api routes from falling through to the frontend SPA handler.
@app.api_route(
    "/api",
    methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"],
    include_in_schema=False,
)
@app.api_route(
    "/api/{path:path}",
    methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"],
    include_in_schema=False,
)
def api_not_found(path: str = ""):
    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="API endpoint not found.",
    )


def _register_spa_routes(application: FastAPI) -> None:
    """Serve the compiled React/Vite bundle and SPA client routes when dist/ is present."""
    index_file = FRONTEND_DIST_DIR / "index.html"
    if not index_file.is_file():
        return

    resolved_dist = FRONTEND_DIST_DIR.resolve()

    @application.api_route(
        "/{full_path:path}",
        methods=["GET", "HEAD"],
        include_in_schema=False,
    )
    def serve_frontend(full_path: str = ""):
        if full_path == "api" or full_path.startswith("api/"):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="API endpoint not found.",
            )

        if full_path:
            if ".." in Path(full_path).parts:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Static asset not found.",
                )
            candidate = (resolved_dist / full_path).resolve()
            if candidate.is_relative_to(resolved_dist) and candidate.is_file():
                return FileResponse(candidate)
            # Return 404 for missing files with extensions instead of serving index.html.
            if "." in Path(full_path).name:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Static asset not found.",
                )

        return FileResponse(resolved_dist / "index.html")


_register_spa_routes(app)
