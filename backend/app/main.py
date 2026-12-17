import asyncio
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import APP_NAME, CORS_ORIGINS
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
