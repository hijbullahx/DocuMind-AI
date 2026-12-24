# DocuMind-AI — Enterprise Document Intelligence & Financial Validation System

An AI-powered document intelligence and automated financial validation platform built with **Django 5.2 LTS + Django REST Framework + Celery/Redis + PostgreSQL** on the backend and **React + TypeScript + Vite + Tailwind CSS** on the frontend.

DocuMind-AI ingests multi-format business documents (PDF, PNG, JPG, TIFF, XLSX, XLS, CSV, TXT), extracts structured invoice headers and line items via schema-constrained LLM calls, enforces deterministic arithmetic and duplicate checks, reconciles documents side by side (PDF-to-PDF and PDF-to-Excel), and exposes full-text search with audited human-in-the-loop corrections.

---

## Core Capabilities

1. **Multi-Format Ingestion (`backend/apps/ingestion/`)**:
   - Digital PDF text & table parsing via `PyMuPDF` (`fitz`) and `pdfplumber`.
   - Scanned PDF & standalone image OCR via pluggable `BaseOCREngine` (`EasyOCREngine`, optional `requirements-ocr.txt`).
   - Multi-sheet `.xlsx` (`openpyxl`), legacy `.xls` (`xlrd`), and `.csv` tabular extraction.
2. **Schema-Validated AI Extraction (`backend/apps/extraction/`)**:
   - Supports **Google Gemini** (`GEMINI_API_KEY` / `GOOGLE_API_KEY`) and **OpenAI** (`OPENAI_API_KEY`) with JSON Schema / Pydantic validation and verbatim `raw_text_evidence` grounding scores.
   - Offline `mock` provider is restricted to local `DEBUG=True` (or explicit `DOCUMIND_ALLOW_MOCK_LLM=True`), never fabricates canned invoices by default, never auto-verifies, and is visibly tagged in both API and UI.
3. **Deterministic Financial Validation & Reconciliation (`backend/apps/validation/`)**:
   - Arithmetic rules (`quantity * unit_price == amount`, `sum(items) == subtotal`, `subtotal + tax == total`), missing-field checks, and duplicate-invoice detection.
   - Two-document cross-reconciliation (`CrossDocumentVerifier`) with configurable monetary tolerance.
4. **Full-Text Search (`backend/apps/documents/search.py`)**:
   - Weighted PostgreSQL Full-Text Search (`SearchVectorField` + `GinIndex`) with automatic multi-field SQLite fallback for local development and XSS-safe highlighted snippets.
   - *Note: Vector/semantic search (`pgvector`) is scheduled under `UPDATE_PLAN.md` item `A7` and is not yet enabled.*
5. **Authenticated Operator Web UI (`frontend/`)**:
   - JWT authentication with `Compliance Auditors` RBAC (`401` unauthenticated, `403` non-auditor).
   - Batch drag-and-drop upload & queue monitor, side-by-side Review Workbench with audited inline corrections, Cross-Reconciliation matrix, and Search.

---

## Repository Structure

```text
DocuMind-AI/
├── README.md                          # Setup, architecture, and verification guide
├── .env.example                       # Documented environment variables
├── docker-compose.yml                 # PostgreSQL (pgvector) + Redis + Backend + Worker + Frontend
├── UPDATE_PLAN.md                     # Upgrade & redesign tracker with live verification evidence
├── scripts/
│   └── generate_samples.py            # Reproducible synthetic sample document generator
├── data/
│   ├── samples/                       # Synthetic PDF, XLSX, CSV, PNG, and TIFF sample files
│   ├── eval/                          # Evaluation benchmark directory (populated in A8)
│   ├── uploads/                       # Runtime uploads (gitignored)
│   └── processed/                     # Intermediate files (gitignored)
├── docs/
│   ├── requirements.md                # Functional and non-functional requirements
│   ├── architecture.md                # Architecture & component design
│   ├── database-schema.md             # Relational schema documentation
│   ├── development-plan.md            # Sprint/task plan
│   ├── progress.md                    # Task history log
│   ├── ai-disclosure.md               # AI tool & prompt transparency disclosure
│   └── walkthrough-script.md          # 3–5 minute demo walkthrough script
├── backend/
│   ├── Dockerfile
│   ├── manage.py
│   ├── requirements.txt               # Pinned runtime dependencies (Django 5.2 LTS)
│   ├── requirements-dev.txt           # Testing & synthetic PDF generation (pytest, reportlab)
│   ├── requirements-ocr.txt           # Optional EasyOCR + PyTorch dependencies
│   ├── documind/                      # Django settings, URLs, WSGI, Celery app
│   ├── apps/
│   │   ├── documents/                 # Models, DRF views/serializers, auth, FTS search, Celery tasks
│   │   ├── ingestion/                 # PDF, image/OCR, and spreadsheet parsers
│   │   ├── extraction/                # Pydantic schemas, prompts, Gemini/OpenAI/Mock clients
│   │   └── validation/                # Arithmetic rules, anomaly rules, cross-verifier
│   └── tests/                         # Pytest unit and integration test suites
└── frontend/
    ├── Dockerfile
    ├── nginx.conf
    ├── package.json
    └── src/                           # React + TypeScript views, components, hooks, API client, tests
```

---

## Quickstart 1 — Docker Compose (Recommended Full Stack)

Runs **PostgreSQL 16 (`pgvector/pgvector:pg16`)**, **Redis 7**, **Django API**, **Celery Worker**, and **React/Nginx Frontend** together.

### Prerequisites
- Docker Engine & Docker Compose v2

### Steps
```bash
# 1. Copy environment template and add your GEMINI_API_KEY or OPENAI_API_KEY
cp .env.example .env

# 2. Build and start all services
docker compose up --build -d

# 3. Seed the local demo Compliance Auditor user (default: auditor / DemoAuditor2026!)
docker compose exec backend python manage.py seed_demo_user

# 4. Verify backend health
curl http://localhost:8000/api/health/
```

Open **http://localhost:3000**, sign in with `auditor` / `DemoAuditor2026!`, and upload sample files from `data/samples/`.

To stop and remove containers:
```bash
docker compose down
```

---

## Quickstart 2 — Local Development (Without Docker)

### Prerequisites
- **Python 3.11+** (tested on Python 3.12 and 3.14)
- **Node.js 22+** and **npm**
- *(Optional)* **PostgreSQL 15+** and **Redis 7+** — for quick local testing without Redis/Postgres, SQLite and `CELERY_TASK_ALWAYS_EAGER=True` work out of the box.

### 1. Backend Setup
```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate

# Install runtime + test dependencies (add `-r requirements-ocr.txt` for local EasyOCR)
pip install --upgrade pip
pip install -r requirements-dev.txt

# Configure environment (set GEMINI_API_KEY or OPENAI_API_KEY for live extraction)
export DJANGO_DEBUG=True
export CELERY_TASK_ALWAYS_EAGER=True
export DOCUMIND_LLM_PROVIDER=gemini
export GEMINI_API_KEY="your-api-key-here"

# Verify checks, apply migrations, and seed demo auditor user
python manage.py check
python manage.py migrate
python manage.py seed_demo_user

# Start the API server on http://127.0.0.1:8000
python manage.py runserver
```

*(If running Redis + Celery asynchronously, set `CELERY_TASK_ALWAYS_EAGER=False` and start a worker in a second terminal:)*
```bash
cd backend && source .venv/bin/activate
celery -A documind worker --loglevel=info
```

### 2. Frontend Setup
```bash
cd frontend
npm ci
npm run dev
```

Open **http://localhost:3000** (Vite proxies `/api/*` to `http://127.0.0.1:8000`). Sign in with `auditor` / `DemoAuditor2026!`.

---

## Sample Documents & Demo Walkthrough

Synthetic, non-sensitive sample documents are checked into `data/samples/` and can be regenerated deterministically at any time:
```bash
backend/.venv/bin/python scripts/generate_samples.py
```

| File in `data/samples/` | Purpose |
| :--- | :--- |
| `invoice_acme_clean.pdf` | Clean digital PDF invoice (`$1,200 + $120 tax = $1,320 USD`) |
| `invoice_acme_ledger.xlsx` | Matching 2-sheet Excel ledger for PDF-to-Excel cross-reconciliation |
| `invoice_math_mismatch.pdf` | Digital PDF with an intentional `$50` arithmetic discrepancy (`$500 + $50 ≠ $600`) |
| `invoice_northwind_services.csv` | Clean multi-row CSV invoice (`$3,300 USD`) |
| `receipt_scanned_sample.png` | Synthetic high-contrast PNG receipt for image/OCR testing |
| `invoice_multipage_sample.tiff` | 2-frame synthetic TIFF document |

See [docs/walkthrough-script.md](docs/walkthrough-script.md) for the step-by-step recorded demo flow.

---

## Environment Variables

All supported variables are documented in [.env.example](.env.example):

| Variable | Default | Description |
| :--- | :--- | :--- |
| `DJANGO_DEBUG` | `True` | Debug mode (`False` enforces secure `DJANGO_SECRET_KEY`, `ALLOWED_HOSTS`, and mock refusal) |
| `DJANGO_SECRET_KEY` | dev default | Django cryptographic secret (required non-insecure value when `DJANGO_DEBUG=False`) |
| `DJANGO_ALLOWED_HOSTS` | `localhost,127.0.0.1` | Comma-separated allowed hostnames when `DJANGO_DEBUG=False` |
| `DB_ENGINE` | `django.db.backends.sqlite3` | Database backend (`django.db.backends.postgresql` for PostgreSQL FTS) |
| `DB_NAME` / `DB_USER` / `DB_PASSWORD` / `DB_HOST` / `DB_PORT` | SQLite / Postgres defaults | Database connection settings |
| `CELERY_BROKER_URL` / `CELERY_RESULT_BACKEND` | `redis://localhost:6379/0` | Redis URLs for Celery |
| `CELERY_TASK_ALWAYS_EAGER` | `False` | Run tasks synchronously in-process (for local dev/tests without Redis) |
| `DOCUMIND_LLM_PROVIDER` | auto-detect | `gemini`, `openai`, or `mock` (offline dev/demo only) |
| `DOCUMIND_LLM_MODEL` | provider default | Optional model override (`gemini-1.5-flash` / `gpt-4o-mini`) |
| `GEMINI_API_KEY` / `GOOGLE_API_KEY` / `OPENAI_API_KEY` | unset | Live LLM provider credentials |
| `DOCUMIND_ALLOW_MOCK_LLM` | `False` | Explicit opt-in required to allow `mock` provider when `DJANGO_DEBUG=False` |
| `DOCUMIND_DEMO_USERNAME` / `DOCUMIND_DEMO_PASSWORD` / `DOCUMIND_DEMO_EMAIL` | `auditor` / `DemoAuditor2026!` | Credentials used by `python manage.py seed_demo_user` |

---

## Running Automated Tests

### Backend
```bash
cd backend
python -m pip check
python manage.py check
python manage.py makemigrations --check --dry-run
pytest -q --tb=short
```

### Frontend
```bash
cd frontend
npm test
npm run build
npm run lint
```

---

## Assessment Compliance & Disclosure
All AI-assisted engineering workflows and prompt strategies are disclosed in [docs/ai-disclosure.md](docs/ai-disclosure.md). Live upgrade tracking and verification evidence are maintained in [UPDATE_PLAN.md](UPDATE_PLAN.md).
