import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent.parent
load_dotenv(BASE_DIR / ".env")

UPLOAD_DIR = Path(os.getenv("HIRESENSE_UPLOAD_DIR", str(BASE_DIR / "uploads")))
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

APP_NAME = os.getenv("HIRESENSE_APP_NAME", "HireSense API")
DATABASE_URL = os.getenv(
    "HIRESENSE_DATABASE_URL",
    f"sqlite:///{BASE_DIR / 'hiresense.db'}",
)
SECRET_KEY = os.getenv(
    "HIRESENSE_SECRET_KEY",
    "hiresense-dev-secret-key-btech-case-study-2026",
)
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

DEMO_EMAIL = os.getenv("HIRESENSE_DEMO_EMAIL", "recruiter@example.com")
DEMO_PASSWORD = os.getenv("HIRESENSE_DEMO_PASSWORD", "hiresense-demo")
