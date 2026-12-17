# HireSense

HireSense is a recruiter-facing Applicant Tracking System (ATS) featuring deterministic resume screening, configurable job criteria versioning, manual review recovery, explainable candidate ranking, audit traceability, four-fifths (80%) fairness parity auditing, and white-box system quality verification.

> **Academic Demonstration Notice:** The included SQLite database, synthetic resumes, and demo login credentials are intended strictly for local academic demonstration and evaluation, not public production deployment.

---

## Main Implemented Features

- **Authentication & Role Protection:** JWT-authenticated workspace with password hashing, session persistence, and protected API routes.
- **Job & Criteria Versioning:** Active/closed job lifecycle management with immutable versioned snapshots covering mandatory skills, half-open `[min, max)` experience bands, passing thresholds, job location, and remote eligibility.
- **Resume Intake & Deterministic Parsing:** Single and bulk PDF/DOCX/TXT resume uploads with rule-based confidence gating (`0.60` cutoff), silent-failure prevention, duplicate detection, and smart bulk role-matching intake.
- **Explainable Screening & Ranking:** Transparent decision traceability (`Shortlisted`, `Waitlisted`, `Rejected`, `Manual review`), application-specific deterministic tie-breaking, side-by-side comparisons, and explicit `Not Ranked` handling for excluded statuses.
- **Manual Review Recovery:** Human-in-the-loop correction and rescreening workflow that preserves original automated parser reliability metrics separately from manually verified outcomes.
- **Fairness Auditing & Investigations:** Four-fifths (`>= 80%`) selection parity evaluation across explicitly declared synthetic metadata cohorts, small-sample warnings, open/closed breach investigation enforcement, historical snapshots, and configurable recurring audit schedules.
- **Audit Trail & System Quality:** Searchable UTC/local-aware chronological event log, CSV exports with formula injection protection, automated Pytest + Coverage.py runner, interactive Control Flow Graph (`V(G) = 14`, `13` feasible basis paths), and parsing reliability analytics.

---

## Technology Stack

- **Frontend:** React 19, Vite, Lucide React, Recharts, Vanilla CSS (`frontend/src/styles/theme.css`)
- **Backend:** Python 3.10+, FastAPI, SQLAlchemy ORM, Pydantic v2, PyJWT, bcrypt, pypdf, python-docx
- **Database:** SQLite (`backend/hiresense.db`)
- **Testing & Coverage:** Pytest, Coverage.py, HTTPX / FastAPI TestClient

---

## Prerequisites

- **Python:** 3.10 or newer (project `.venv` currently runs Python 3.14)
- **Node.js & npm:** Node.js 20+ (Node.js 22 recommended) and npm 9+

---

## Installation & Setup

Extract the ZIP and open a terminal in the extracted `HireSense/` directory. Use separate terminals for the backend and frontend.

### 1. Backend Setup

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Start the FastAPI backend on port `8001`:

```bash
python -m uvicorn app.main:app --host 127.0.0.1 --port 8001
```

### 2. Frontend Setup

Open a second terminal in the extracted `HireSense/` directory.

```bash
cd frontend
npm ci
npm run dev -- --host 127.0.0.1 --port 5173
```

---

## Localhost Addresses & Demo Credentials

- **Frontend Application:** http://localhost:5173
- **Backend API & Docs:** http://127.0.0.1:8001 (`http://127.0.0.1:8001/docs`)
- **Demo Recruiter Email:** `recruiter@example.com`
- **Demo Password:** `hiresense-demo` (or click **Demo account** on the login page)

---

## Environment Configuration

Copy `backend/.env.example` to `backend/.env` if custom overrides are needed. When using the example relative database URL, start the backend from the `backend/` directory so the supplied demonstration database is used:

| Variable | Purpose | Default |
|---|---|---|
| `HIRESENSE_DATABASE_URL` | SQLite connection string | `sqlite:///./hiresense.db` |
| `HIRESENSE_SECRET_KEY` | Token signing key | Local demo fallback key |
| `HIRESENSE_CORS_ORIGINS` | Allowed frontend origins | `http://localhost:5173,http://127.0.0.1:5173` |
| `HIRESENSE_DEMO_EMAIL` / `HIRESENSE_DEMO_PASSWORD` | Recruiter demo credentials | `recruiter@example.com` / `hiresense-demo` |
| `VITE_API_TARGET` | Vite `/api` proxy target | `http://127.0.0.1:8001` |

---

## Database & Synthetic Data

- The demonstration SQLite database resides at `backend/hiresense.db` alongside synthetic uploaded resumes in `backend/uploads/`.
- Startup runs idempotent additive schema upgrades (`app/db/migrate.py`) without deleting or resetting existing candidate, application, screening, fairness, or audit records.

---

## Automated Testing & Coverage

All automated tests run against an isolated temporary test database and never alter `backend/hiresense.db`:

```bash
cd backend
.venv/bin/coverage run -m pytest -v
.venv/bin/coverage report -m
```

---

## Safely Restarting the Application

1. Stop any running Vite (`port 5173`) or HireSense Uvicorn (`port 8001`) processes without terminating unrelated services on other ports.
2. In the backend directory, activate the virtual environment and start the backend first (`python -m uvicorn app.main:app --host 127.0.0.1 --port 8001`).
3. In a separate terminal in the frontend directory, start the frontend (`npm run dev -- --host 127.0.0.1 --port 5173`) and open `http://localhost:5173`.
