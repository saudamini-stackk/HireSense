import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent.parent
load_dotenv(BASE_DIR / ".env")


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


# Hosted deployment mode (e.g. Render Docker service) enforces stronger secrets
# and disables default demo credential autofill on the login screen.
IS_HOSTED = _env_bool("HIRESENSE_HOSTED", False)

# Optional data directory lets a Render persistent disk store SQLite + uploads together
# without requiring a disk on free-tier ephemeral deployments.
DATA_DIR = Path(os.getenv("HIRESENSE_DATA_DIR", str(BASE_DIR)))
DATA_DIR.mkdir(parents=True, exist_ok=True)

UPLOAD_DIR = Path(os.getenv("HIRESENSE_UPLOAD_DIR", str(DATA_DIR / "uploads")))
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

FRONTEND_DIST_DIR = Path(
    os.getenv("HIRESENSE_FRONTEND_DIST", str(BASE_DIR.parent / "frontend" / "dist"))
)

APP_NAME = os.getenv("HIRESENSE_APP_NAME", "HireSense API")
DATABASE_URL = os.getenv(
    "HIRESENSE_DATABASE_URL",
    f"sqlite:///{DATA_DIR / 'hiresense.db'}",
)
if DATABASE_URL.startswith("sqlite:///"):
    _db_file = DATABASE_URL.removeprefix("sqlite:///")
    if _db_file and _db_file != ":memory:":
        Path(_db_file).parent.mkdir(parents=True, exist_ok=True)

DEFAULT_DEV_SECRET_KEY = "hiresense-dev-secret-key-btech-case-study-2026"
_PLACEHOLDER_SECRETS = {
    "",
    DEFAULT_DEV_SECRET_KEY,
    "change-this-development-secret-key-before-deployment",
}
SECRET_KEY = os.getenv("HIRESENSE_SECRET_KEY", DEFAULT_DEV_SECRET_KEY)

ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = int(
    os.getenv("HIRESENSE_ACCESS_TOKEN_EXPIRE_MINUTES", "480")
)
REMEMBER_TOKEN_EXPIRE_MINUTES = int(
    os.getenv("HIRESENSE_REMEMBER_TOKEN_EXPIRE_MINUTES", "10080")
)

_raw_origins = os.getenv(
    "HIRESENSE_CORS_ORIGINS",
    "http://localhost:5173,http://127.0.0.1:5173",
)
CORS_ORIGINS = [origin.strip() for origin in _raw_origins.split(",") if origin.strip()]

DEFAULT_DEMO_PASSWORD = "hiresense-demo"
DEMO_EMAIL = os.getenv("HIRESENSE_DEMO_EMAIL", "recruiter@example.com")
DEMO_PASSWORD = os.getenv("HIRESENSE_DEMO_PASSWORD", DEFAULT_DEMO_PASSWORD)


def validate_runtime_security() -> None:
    """Validate required non-default secrets when running in hosted deployment mode."""
    if not IS_HOSTED:
        return

    secret = (SECRET_KEY or "").strip()
    if secret in _PLACEHOLDER_SECRETS or len(secret) < 32:
        raise RuntimeError(
            "Hosted deployment requires HIRESENSE_SECRET_KEY to be set to a random secret "
            "of at least 32 characters."
        )

    demo_pwd = (DEMO_PASSWORD or "").strip()
    if not demo_pwd or demo_pwd == DEFAULT_DEMO_PASSWORD or len(demo_pwd) < 10:
        raise RuntimeError(
            "Hosted deployment requires a non-default HIRESENSE_DEMO_PASSWORD "
            "(at least 10 characters)."
        )
