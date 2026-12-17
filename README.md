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
| `HIRESENSE_APP_NAME` | API display title | `HireSense API` |
| `HIRESENSE_HOSTED` | Enables hosted secret validation and disables demo autofill | `false` |
| `HIRESENSE_DATA_DIR` | Optional base directory for `hiresense.db` and `uploads/` | `backend/` |
| `HIRESENSE_DATABASE_URL` | SQLite connection string | `sqlite:///<data_dir>/hiresense.db` |
| `HIRESENSE_UPLOAD_DIR` | Directory for uploaded resume files | `<data_dir>/uploads` |
| `HIRESENSE_SECRET_KEY` | JWT signing key (must be >= 32 random chars when hosted) | Local dev fallback key |
| `HIRESENSE_CORS_ORIGINS` | Allowed local dev origins | `http://localhost:5173,http://127.0.0.1:5173` |
| `HIRESENSE_DEMO_EMAIL` | Initial recruiter email created when DB is empty | `recruiter@example.com` |
| `HIRESENSE_DEMO_PASSWORD` | Initial recruiter password (non-default, >= 10 chars when hosted) | `hiresense-demo` |
| `VITE_API_TARGET` | Vite `/api` proxy target during local development | `http://127.0.0.1:8001` |

---

## Deploying on Render (Single Docker Web Service)

HireSense includes a root multi-stage [Dockerfile](Dockerfile) that compiles the React/Vite frontend using Node.js 22 (`npm ci`) and serves both `/api/*` endpoints and client-side SPA routes from a single-worker FastAPI + Uvicorn server.

1. Push the clean repository to GitHub (`.gitignore` and `.dockerignore` automatically exclude local `.env`, `hiresense.db`, `uploads/`, backups, ZIP files, `node_modules`, and `.venv`).
2. In Render, create a **New Web Service** connected to the repository and set **Language / Runtime** to **Docker**.
3. Set **Health Check Path** to `/api/health`.
4. Configure the required Environment Variables in the Render dashboard before deploying:
   - `HIRESENSE_HOSTED=true`
   - `HIRESENSE_SECRET_KEY` — random secret key (`>= 32` characters)
   - `HIRESENSE_DEMO_EMAIL` — recruiter login email
   - `HIRESENSE_DEMO_PASSWORD` — strong non-default recruiter password (`>= 10` characters; never commit secrets to GitHub)
5. **Storage & Database Behavior:**
   - When starting with an empty database, HireSense idempotently seeds the configured recruiter account, synthetic jobs, applications, and audit dimensions.
   - **Free-tier notice:** Free Render Web Services use temporary (ephemeral) container storage, so new uploads or changes made on a free hosted instance may be lost after restarts or redeploys.
   - **Optional persistent disk:** On paid Render plans, attach a Persistent Disk (for example mounted at `/var/data`) and set `HIRESENSE_DATA_DIR=/var/data` so SQLite records and uploaded resumes persist across restarts.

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
