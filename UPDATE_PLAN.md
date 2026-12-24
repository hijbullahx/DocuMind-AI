# DocuMind-AI — Upgrade & Redesign Execution Plan

**Created:** 2026-12-23  
**Scope:** Senior AI Engineer assessment submission readiness, defect remediation, assignment completeness, hardening, and operator-first UI/UX redesign.  
**Protocol:** Execute **one item at a time** in the accepted order. Update each item's **Status**, **Date**, and **Evidence** upon completion and stop for explicit acceptance before starting the next item.

---

## 1. Verified Baseline (2026-12-23 Review)

Baseline audited independently against `DocuMind-AI-review.zip` (167 tracked files) and cross-checked against the working tree:

### Verified Passing
- **Backend test suite:** `381 passed, 1 skipped` (real-OCR smoke test, opt-in). Executed without EasyOCR/Torch installed, on Python 3.12, with **Django 6.1.4** resolved from the unpinned `django>=5.0.0` requirement in `backend/requirements.txt`.
- **Frontend test suite & build:** `116/116` Node unit tests pass (`npm test`), production build succeeds (`npm run build`, single ~440 kB JS chunk), linter (`oxlint`) reports `0 errors / 6 warnings`.
- **Authentication & RBAC:** Unauthenticated `GET /api/documents/` returns `401`; authenticated user without `Compliance Auditors` permission returns `403`.
- **Search XSS defense:** `safe_highlight()` in `backend/apps/documents/search.py` HTML-escapes text before wrapping matched tokens in `<mark>` tags (no stored XSS in snippets).
- **Secret hygiene:** No real secrets or `.env` files found in tracked files.

### Verified Defects (Reproduced Live)
- **P0-1 — Fresh install broken:** `manage.py check` and `manage.py migrate` fail with `postgres.E005` because `Document.search_vector` (`SearchVectorField`) and its `GinIndex` require `'django.contrib.postgres'` in `INSTALLED_APPS`, which `backend/documind/settings.py` omits. Pytest passed only because its test runner bypassed system checks; CI's `python manage.py check` step fails.
- **P0-2 — Failed-job reprocessing silently does nothing:** `POST /api/documents/{id}/reprocess/` on a `FAILED` document returns `202 Accepted`, but the document stays `FAILED`. `process_document_task` only claims `QUEUED` (adding `FAILED` only when `self.request.retries > 0`), so the frontend retry path (`api.reprocessDocument(id, false)`) never re-runs a failed document.
- **P0-3 — Broker-down upload/reprocess crashes and orphans data:** When Redis is down, `process_document_task.delay()` raises after `Document.objects.create()`, returning `500` and leaving an orphan `QUEUED` row forever. Same pattern on `reprocess` (and async reconciliation paths).
- **P0-4 — Mock provider fabricates verified invoices:** With `DOCUMIND_LLM_PROVIDER=mock`, `tasks.py` injects `DEFAULT_MOCK_INVOICE_JSON`, turning any document (including unrelated text) into `INV-MOCK-001`, `"Mock Supplier LLC"`, total `110.00`, validation `VERIFIED`. No production guard (`DEBUG=False`) and no mock/demo badge in API metadata or UI.

### Assignment Gaps Checked Against Brief
- **G1 — Semantic search absent:** Only PostgreSQL FTS + SQLite fallback exist. `README.md`, `docs/architecture.md`, `docs/database-schema.md`, and `docs/ai-disclosure.md` claim `pgvector` + an embedding model, but no embedding code, field, or dependency exists.
- **G2 — No evaluation dataset or report:** `data/eval/` and `data/samples/` contain only `.gitkeep`. No labeled dataset, no evaluation script, and no measured accuracy/latency/success/failure metrics.
- **G3 — Unrunnable README & setup:** `README.md` setup section is a placeholder. Missing `.env.example`, `Dockerfile`/`docker-compose.yml`, demo/auditor seeding command, sample files, and walkthrough script.
- **G4 — 1000-page scenario unhandled:** Full `raw_text` sent to LLM in a single call, Celery hard limit is 300s, `pdfplumber` table extraction + sequential OCR run over every page, upload cap is 25 MB, and there are no page/row/cell/pixel caps.
- **G5 — Stale / overclaiming docs:** `docs/progress.md` marks `TASK-014..021` incomplete despite existing frontend; `docs/architecture.md` cites nonexistent `apps/search/semantic.py` and `apps/api/`; `docs/database-schema.md` shows nonexistent `embedding VECTOR` and omits `CrossReconciliation`/`search_vector`; `docs/SESSION_HANDOFF_TASK013.md` is a stale internal handoff.
- **G6 — Parser gaps:** `ImageParser` OCRs only the first frame of multi-page TIFFs (`page_count=1` hardcoded); no image decompression-bomb pixel cap; no spreadsheet row/column/cell caps; upload validation checks file extension only (no magic-byte sniffing).
- **G7 — Processing history & integrity gaps:** No job/attempt table, per-stage timings, Celery task ID, or file content hash; `PARTIAL_SUCCESS` ingestion collapsed to `SUCCESS`; duplicate-invoice check is a racy `iexact` query without normalized uniqueness; `ValidationError.dismiss()` has no API endpoint or UI action; original uploaded file is not exposed to the review UI.
- **G8 — Security/ops gaps:** No DRF throttling (including login), JWT access+refresh stored in `localStorage`, Gemini API key passed in URL query string, `DEBUG` defaults to `True`, DB password defaults to `"postgres"`, no `django-cors-headers` config for separately hosted frontend, unpinned deps (Django 6.1.4), test/dev packages (`pytest`, `reportlab`) in production `requirements.txt`, shallow `/api/health/` (no DB/Redis/worker/LLM check), no structured logging or correlation IDs.
- **G9 — Frontend UX/architecture gaps:** No URL routing/deep links (state-only nav loses place on refresh), dashboard metrics fire 5 list requests and miscount validation-`FAILED` while ignoring `QUEUED`, dark-only theme, pervasive 10–12px text, only ~19 ARIA attributes, no bulk review actions, no original-document viewer with page/evidence highlighting.

### Explicitly NOT Verified at Baseline
- Real OCR inference (EasyOCR / Torch or Tesseract on live scanned PDFs/images).
- Real LLM provider API calls (live Gemini or OpenAI responses and real extraction accuracy).
- Live PostgreSQL Full-Text Search (`SearchVectorField` + `GinIndex` query plan on PostgreSQL 15+).
- 1000-page document load/memory/latency characteristics.

---

## 2. Part A — UPGRADE Plan (Correctness, Completeness, Security, Performance)

> Status legend: `PENDING` | `IN_PROGRESS` | `DONE` | `PARTIALLY_VERIFIED` | `BLOCKED` | `MANUAL_USER`

---

### A1 — Fix Fresh Install, Pin Dependencies & Repair CI
- **ID:** `A1` | **Priority:** `P0` | **Status:** `PARTIALLY_VERIFIED` *(Backend & fresh-install checks verified locally on 2026-12-24; frontend suite not re-run because `node`/`npm` is not installed on this Linux host, and GitHub Actions CI run pending push)*
- **Dependencies:** None
- **Files likely touched:**
  - `backend/documind/settings.py`
  - `backend/requirements.txt`
  - `backend/requirements-dev.txt` (new)
  - `backend/requirements-ocr.txt` (new, optional heavy EasyOCR/Torch split)
  - `.github/workflows/ci.yml`
  - `backend/tests/test_system_checks.py` (new)
- **Scope / What changes:**
  1. Add `'django.contrib.postgres'` to `INSTALLED_APPS` in `backend/documind/settings.py`.
  2. Pin Django explicitly to the tested 5.x LTS/5.2 line (or explicitly chosen 5.x/6.x version — see Open Question 1) and pin all direct runtime dependencies in `backend/requirements.txt`.
  3. Move test/dev-only packages (`pytest`, `pytest-django`, `reportlab`, etc.) out of `backend/requirements.txt` into `backend/requirements-dev.txt` (`-r requirements.txt`). Separate optional heavy OCR (`easyocr`) if desired so base CI installs fast and cleanly while keeping OCR documented.
  4. Verify `python manage.py makemigrations --check --dry-run` produces no drift after adding `django.contrib.postgres`.
  5. Update `.github/workflows/ci.yml` to install `requirements-dev.txt` and ensure `pip check`, `manage.py check`, `manage.py makemigrations --check --dry-run`, `manage.py migrate --no-input`, and `pytest` all pass cleanly.
- **Acceptance criteria:**
  - `python manage.py check` exits `0` with zero errors on both SQLite and PostgreSQL configs.
  - `python manage.py makemigrations --check --dry-run` exits `0` (no ungenerated migrations).
  - Fresh database (`rm -f /tmp/test_fresh.sqlite3 && DB_NAME=/tmp/test_fresh.sqlite3 python manage.py migrate --no-input`) completes cleanly.
  - `manage.py runserver` boots without startup errors and `GET /api/health/` returns `200`.
  - Production `requirements.txt` contains pinned versions and no `pytest`/`reportlab`.
- **Verification:**
  - Automated: `backend/tests/test_system_checks.py` asserting `call_command('check')` passes; full `pytest -q` and `npm test` + `npm run build` + `npm run lint`.
  - CLI proof: run `python -m pip check`, `python manage.py check`, `python manage.py makemigrations --check --dry-run`, fresh SQLite `migrate`, and short `runserver` + `GET /api/health/` probe.

---

### A2 — Fix Failed-Job Reprocessing End to End
- **ID:** `A2` | **Priority:** `P0` | **Status:** `PARTIALLY_VERIFIED` *(Backend API + real-task regression tests verified on 2026-12-24; frontend `useUploadQueue.ts` + `upload_queue.test.ts` updated but `npm test`/`build`/`lint` not run because `node`/`npm` is not installed on this Linux host)*
- **Dependencies:** `A1`
- **Files likely touched:**
  - `backend/apps/documents/views.py` (`DocumentViewSet.reprocess`)
  - `backend/apps/documents/tasks.py` (`process_document_task`)
  - `frontend/src/hooks/useUploadQueue.ts`
  - `frontend/src/services/api.ts`
  - `backend/tests/test_celery_tasks.py`
  - `backend/tests/test_document_api.py`
  - `frontend/src/tests/upload_queue.test.ts`
- **Scope / What changes:**
  1. In `DocumentViewSet.reprocess`: atomically transition a retryable document (`FAILED`, or `SUCCESS`/`PARTIAL_SUCCESS` when `force=True`) to `QUEUED` (clearing `error_message` and recording an `AuditLog` entry with the authenticated operator) inside a DB transaction using a conditional `update()` guard (`exclude(status=PROCESSING)`), returning `409` if already `PROCESSING` or concurrently claimed.
  2. In `process_document_task`: allow claiming `QUEUED` (and `FAILED` on retries or explicit retry) consistently so `reprocess(force=False)` on a `FAILED` document always transitions `FAILED -> QUEUED -> PROCESSING -> SUCCESS/FAILED`.
  3. Return accurate status in the `202` response (`doc.status` after transition / eager run).
  4. Verify frontend `retryItem` in `useUploadQueue.ts` works with `reprocessDocument(id, false)` and updates UI state cleanly.
- **Acceptance criteria:**
  - Calling `POST /api/documents/{id}/reprocess/` with `{"force": false}` on a `FAILED` document transitions it to `QUEUED` and executes `process_document_task` to completion (`SUCCESS` with extraction + validation populated, or `FAILED` with updated error).
  - Calling `reprocess` with `{"force": false}` on `SUCCESS` still returns `400`; on `PROCESSING` still returns `409`.
  - Concurrent reprocess calls cannot double-claim a document.
- **Verification:**
  - Regression test in `backend/tests/test_document_api.py` with `CELERY_TASK_ALWAYS_EAGER=True` (NOT mocking `.delay`): creates a `FAILED` document, POSTs `/api/documents/{id}/reprocess/` with `{"force": false}`, and asserts the real task runs and updates `Document.status == SUCCESS` and creates `InvoiceExtraction`.
  - Unit test in `backend/tests/test_celery_tasks.py` testing atomic claim semantics on `FAILED` vs `QUEUED` vs `PROCESSING`.
  - Frontend test in `frontend/src/tests/upload_queue.test.ts`.

---

### A3 — Safe Enqueue on Broker Failure (No 500 + Orphan)
- **ID:** `A3` | **Priority:** `P0` | **Status:** `PARTIALLY_VERIFIED` *(Backend upload/reprocess/reconciliation broker-down tests verified on 2026-12-24; frontend `useUploadQueue.ts` + `upload_queue.test.ts` updated but `npm test`/`build`/`lint` not run because `node`/`npm` is not installed on this Linux host)*
- **Dependencies:** `A2`
- **Files likely touched:**
  - `backend/apps/documents/views.py` (`create`, `reprocess`, `CrossReconciliationViewSet` if async dispatch added)
  - `backend/apps/documents/tasks.py` (helper `enqueue_document_processing` or safe dispatch wrapper)
  - `backend/tests/test_document_api.py`
  - `frontend/src/hooks/useUploadQueue.ts` (handle `503` / `FAILED` enqueue response cleanly)
- **Scope / What changes:**
  1. Wrap document creation and reprocess state transition cleanly with `transaction.atomic()` and dispatch Celery via a dedicated enqueue helper (using `transaction.on_commit` where appropriate or explicit post-commit enqueue with structured exception handling for `kombu.exceptions.OperationalError` / `redis.exceptions.RedisError` / connection errors).
  2. When broker dispatch fails on upload (`POST /api/documents/`): do **not** return an unhandled `500` or leave an orphan `QUEUED` record. Explicitly transition the persisted `Document` to `status=FAILED`, `error_message="Task broker unavailable; retry processing when worker queue recovers."`, `metadata["enqueue_failed"] = True`, and return `503 Service Unavailable` with the `document_id` and retryable payload (or rollback option — see Open Question 2; default: persist as retryable `FAILED` + `503` so the uploaded file is not silently lost and can be retried once Redis recovers).
  3. Apply the exact same safe-enqueue guard on `POST /api/documents/{id}/reprocess/`: if broker dispatch fails, revert/mark `FAILED` with clear broker error message and return `503` instead of `500`.
  4. Apply the same guard to any async reconciliation dispatch (currently `CrossReconciliationViewSet` executes synchronously; document and guard `reconcile_documents_task.delay` if invoked).
- **Acceptance criteria:**
  - Simulating Redis/broker down (`process_document_task.delay` raising `ConnectionError` / `OperationalError`) during `POST /api/documents/` returns `503` (not `500`) with structured JSON error and zero orphan `QUEUED` documents in DB.
  - Simulating broker down during `POST /api/documents/{id}/reprocess/` returns `503` (not `500`) and leaves the document in retryable `FAILED` state.
  - Once broker recovers, calling `POST /api/documents/{id}/reprocess/` succeeds and processes the document.
- **Verification:**
  - New regression tests in `backend/tests/test_document_api.py` patching `process_document_task.delay` to raise broker connection error on both `create` and `reprocess`, verifying HTTP `503`, DB state (`FAILED`, not `QUEUED`), and subsequent recovery via `reprocess`.

---

### A4 — Neutralize Mock LLM Fabrication & Add Production Guards
- **ID:** `A4` | **Priority:** `P0` | **Status:** `PARTIALLY_VERIFIED` *(Backend guards, non-fabricating mock path, metadata/serializer tagging, and 6 new backend regression tests verified on 2026-12-24; frontend banner/badge + unit test added but `npm test`/`build`/`lint` not run because `node`/`npm` is not installed on this Linux host)*
- **Dependencies:** `A1`
- **Files likely touched:**
  - `backend/documind/settings.py` (`DOCUMIND_ALLOW_MOCK_LLM` flag)
  - `backend/apps/extraction/llm_client.py` (`LLMExtractionClient._discover_provider`, `MockLLMProvider`)
  - `backend/apps/documents/tasks.py` (remove `DEFAULT_MOCK_INVOICE_JSON` production fallback, record `is_mock_extraction` in `Document.metadata` / `InvoiceExtraction.llm_model`)
  - `backend/apps/documents/serializers.py` (expose `is_mock` / provider provenance cleanly)
  - `frontend/src/types/document.ts`
  - `frontend/src/components/review/ReviewWorkspaceHeader.tsx` & `frontend/src/views/DashboardOverview.tsx` (visible `DEMO / MOCK DATA` warning banner/badge whenever `llm_model` or metadata indicates mock extraction)
  - `backend/tests/test_llm_client.py`, `backend/tests/test_celery_tasks.py`, `backend/tests/test_security_hardening.py`
- **Scope / What changes:**
  1. Refuse `DOCUMIND_LLM_PROVIDER=mock` when `DEBUG=False` unless `DOCUMIND_ALLOW_MOCK_LLM=True` is explicitly set (raise `LLMConfigurationError`, failing the task cleanly with a configuration error message rather than fabricating invoices).
  2. Remove the silent canned `DEFAULT_MOCK_INVOICE_JSON` (`INV-MOCK-001` / `"Mock Supplier LLC"`) fallback from the default production task path in `tasks.py`. Require explicit test injection (`canned_response` in unit tests) or, when `DOCUMIND_LLM_PROVIDER=mock` is explicitly allowed in local demo mode, produce clearly labelled demo output marked `metadata["extraction_mode"] = "mock"`, `metadata["is_mock"] = True`, `llm_model = "mock-demo"` — and never mark an ungrounded mock extraction as `VERIFIED` (set `NEEDS_REVIEW` or add an `INFO`/`WARNING` validation finding `MOCK_EXTRACTION_USED`).
  3. Surface an unmistakable **"Simulated / Mock Extraction"** banner/badge in the API response and frontend Review Workbench & document list whenever `is_mock` is true.
- **Acceptance criteria:**
  - With `DEBUG=False` and `DOCUMIND_LLM_PROVIDER=mock` (and `DOCUMIND_ALLOW_MOCK_LLM` unset/False), `LLMExtractionClient` and `process_document_task` refuse to run and record a clear `CONFIG_ERROR` failure.
  - With `DEBUG=True` and `DOCUMIND_LLM_PROVIDER=mock`, mock output is explicitly tagged `is_mock: true`, never silently masquerades as `VERIFIED`, and renders a visible warning badge in the UI.
  - Existing unit tests that pass explicit `MockLLMProvider(canned_response=...)` continue to pass.
- **Verification:**
  - Unit & integration tests in `test_llm_client.py`, `test_celery_tasks.py`, and `test_security_hardening.py` testing `DEBUG=False` refusal, `ALLOW_MOCK=True` override, metadata tagging, and non-`VERIFIED` mock status; frontend test verifying mock badge logic.

---

### A5 — Submission Runnability (README, `.env.example`, Docker Compose, Seed Command, Samples & Walkthrough Script)
- **ID:** `A5` | **Priority:** `P0` | **Status:** `PARTIALLY_VERIFIED` *(Clean-DB README walkthrough, `seed_demo_user`, synthetic sample generation & ingestion, and 401 backend tests verified on 2026-12-24; live `docker compose up` and frontend `npm` commands not run locally because Docker and Node/npm are not installed on this Linux host)*
- **Dependencies:** `A1`, `A2`, `A3`, `A4`
- **Files likely touched:**
  - `.env.example` (new)
  - `backend/Dockerfile` (new)
  - `frontend/Dockerfile` (new)
  - `docker-compose.yml` (new: `postgres`, `redis`, `backend`, `worker`, `frontend`)
  - `backend/apps/documents/management/commands/seed_demo_data.py` (new: idempotent demo auditor user + optional sample doc loader)
  - `data/samples/` (synthetic generated samples: clean digital PDF invoice, scanned/image PNG receipt, multi-page TIFF or JPG, XLSX ledger, CSV invoice, plus an arithmetic-mismatch PDF for demoing validation)
  - `scripts/generate_samples.py` (new: reproducible synthetic sample generator)
  - `docs/walkthrough-script.md` (new: step-by-step demo recording script for the user)
  - `README.md` (complete local + Docker quickstart, env var table, seeded credentials, architecture matching code, sample workflow)
- **Scope / What changes:**
  1. Create `.env.example` documenting every backend and frontend environment variable with safe local defaults (no real secrets).
  2. Create `backend/Dockerfile`, `frontend/Dockerfile`, and `docker-compose.yml` running PostgreSQL 16 (pgvector-ready image `pgvector/pgvector:pg16`), Redis 7, Django backend, Celery worker, and Vite/Nginx frontend with healthchecks.
  3. Add management command `python manage.py seed_demo_user` (or `seed_demo_data`) that idempotently provisions `Compliance Auditors` and creates a clearly documented local demo auditor account (credentials configurable via env vars, refused in `DEBUG=False` without `--force`).
  4. Generate synthetic, copyright-free sample documents in `data/samples/` covering PDF, PNG/JPG, XLSX, and CSV (including a PDF+XLSX matching pair for reconciliation and a math-mismatch PDF for review).
  5. Replace the placeholder setup section in `README.md` with exact copy-pasteable local setup and Docker Compose instructions, verification commands, and troubleshooting.
  6. Write `docs/walkthrough-script.md` with a 3–5 minute demo script covering login, batch upload, review/correction, cross-reconciliation, and search.
- **Acceptance criteria:**
  - Following `README.md` from a clean checkout boots backend + worker + frontend cleanly.
  - `python manage.py seed_demo_user` creates a working auditor account that logs in via `POST /api/auth/login/` and accesses `GET /api/documents/` with `200`.
  - `docker compose config` validates cleanly (and full `docker compose up --build` smoke test if Docker daemon is available locally; if Docker is not available in this environment, document exact validation status honestly).
  - `data/samples/` contains real synthetic PDF, PNG, XLSX, and CSV files generated by `scripts/generate_samples.py`.
- **Verification:**
  - Clean-checkout local walkthrough test executed via shell commands (fresh DB migrate -> seed user -> login -> upload sample -> inspect -> reconcile -> search).
  - `docker compose config` (plus `docker compose up` smoke test if Docker is installed/running).
  - Automated test for `seed_demo_user` management command.

---

### A6 — Honest Documentation Alignment Pass
- **ID:** `A6` | **Priority:** `P0` | **Status:** `PENDING`
- **Dependencies:** `A5`
- **Files likely touched:**
  - `README.md`
  - `docs/architecture.md`
  - `docs/database-schema.md`
  - `docs/progress.md`
  - `docs/ai-disclosure.md`
  - `docs/requirements.md`
  - `docs/SESSION_HANDOFF_TASK013.md` (delete or move to `docs/archive/` — recommended: delete stale internal handoff)
- **Scope / What changes:**
  1. Audit every claim in `README.md`, `docs/architecture.md`, `docs/database-schema.md`, `docs/progress.md`, and `docs/ai-disclosure.md` against the actual codebase.
  2. Update `docs/architecture.md` directory tree and component diagram to reflect actual layout (`apps/documents/`, `apps/ingestion/`, `apps/extraction/`, `apps/validation/`; remove phantom `apps/search/semantic.py` and `apps/api/`). Mark semantic search (`pgvector`) truthfully as "Planned (A7)" until A7 lands, then update in A7.
  3. Update `docs/database-schema.md` to match `backend/apps/documents/models.py` accurately (`Document.search_vector`, `Document.validation_status`, `Document.metadata`, `CrossReconciliation`, `LineItem`, `ValidationError` dismissal fields, `AuditLog` immutability; remove phantom `embedding VECTOR` until A7).
  4. Update `docs/progress.md` so `TASK-014..021` accurately reflect implemented status and cross-link `UPDATE_PLAN.md` for post-audit upgrades.
  5. Update `docs/ai-disclosure.md` to remove the unimplemented "Embedding Model" claim (until A7 lands) and accurately describe current runtime AI usage.
  6. Remove stale internal `docs/SESSION_HANDOFF_TASK013.md`.
- **Acceptance criteria:**
  - Zero references to nonexistent modules (`apps/search/semantic.py`, `apps/api/`), unimplemented columns (`embedding VECTOR` before A7), or contradicted task statuses.
  - Every file path and endpoint referenced in docs exists in the repo.
- **Verification:**
  - Automated/scripted grep verification across `README.md` and `docs/*.md` checking referenced file paths and removed phantom claims; full backend + frontend test suites remain green.

---

### A7 — Real Semantic Search (Embeddings + `pgvector` + Hybrid Ranking)
- **ID:** `A7` | **Priority:** `P1` | **Status:** `PENDING`
- **Dependencies:** `A1`, `A5`, `A6`
- **Files likely touched:**
  - `backend/requirements.txt` (add `pgvector` pinned)
  - `backend/apps/extraction/embeddings.py` (new: `BaseEmbeddingProvider`, `GeminiEmbeddingProvider`, `OpenAIEmbeddingProvider`, `LocalHashOrDisabledFallback`, `FakeEmbeddingProvider` for tests)
  - `backend/apps/documents/models.py` + new migration (`Document.embedding` via `pgvector.django.VectorField` on Postgres or JSON/nullable fallback on SQLite, plus HNSW/IVFFlat Postgres index migration guarded by `connection.vendor == 'postgresql'`)
  - `backend/apps/documents/tasks.py` (generate & persist embedding on ingest/reprocess/correction)
  - `backend/apps/documents/search.py` (hybrid RRF / weighted keyword + cosine similarity ranking; `mode=keyword|semantic|hybrid`; SQLite cosine-similarity fallback on stored JSON vector for local dev/tests; graceful degradation to keyword search with explicit `semantic_available: false` flag when no embedding provider is configured)
  - `backend/apps/documents/views.py` (`GET /api/documents/search/?mode=hybrid|keyword|semantic`)
  - `frontend/src/types/search.ts`, `frontend/src/services/api.ts`, `frontend/src/views/SearchView.tsx` (basic mode parameter plumbing; full visual polish in `B5`)
  - `backend/tests/test_semantic_search.py` (new)
  - `docs/architecture.md`, `docs/database-schema.md`, `docs/ai-disclosure.md`, `README.md`, `.env.example` (update truthfully in the same item)
- **Scope / What changes:**
  1. Implement modular `BaseEmbeddingProvider` supporting Gemini (`text-embedding-004` / `gemini-embedding-001`) and OpenAI (`text-embedding-3-small`) via REST (consistent with `llm_client.py`, zero bloat), configured via `DOCUMIND_EMBEDDING_PROVIDER` / `DOCUMIND_EMBEDDING_MODEL` / `DOCUMIND_EMBEDDING_DIM`.
  2. Store document embeddings cleanly (native `pgvector` column + cosine index on PostgreSQL 16; portable fallback so SQLite dev/tests still run `migrate` and cosine-similarity unit tests cleanly).
  3. Generate embeddings during `process_document_task` (from structured summary + bounded raw text) and refresh on manual correction; never fail ingestion if embeddings are unconfigured or temporarily unavailable (log warning, record `metadata["embedding_status"]`).
  4. Extend `GET /api/documents/search/` with `mode=keyword|semantic|hybrid` (default `hybrid` when embeddings exist, gracefully falling back to `keyword` with `degraded_reason` metadata when unavailable). Combine FTS rank + cosine similarity via Reciprocal Rank Fusion (RRF).
  5. **Honest-scope fallback (if user chooses to defer live embeddings due to time/API budget):** If live embedding APIs are not enabled, implement the pluggable embedding architecture + `FakeEmbeddingProvider` tests OR explicitly document keyword-only FTS as the delivered scope and remove semantic search claims from all docs — **never** ship a fake/TF-IDF search labelled as vector semantic search.
- **Acceptance criteria:**
  - With a fake/deterministic embedder in tests, semantic query ("cloud infrastructure hosting") retrieves a document containing "AWS EC2 compute services" with zero overlapping keywords.
  - Hybrid mode blends keyword + semantic results via RRF and returns `mode_used`, `semantic_available`, and `similarity_score`.
  - When no embedding provider is configured, `mode=semantic` degrades gracefully with explicit `semantic_available: false` and `degraded_reason` (no 500).
  - Migrations succeed on both SQLite and PostgreSQL (`pgvector/pgvector:pg16`).
- **Verification:**
  - `backend/tests/test_semantic_search.py` covering embedding generation, cosine similarity ranking, hybrid RRF fusion, and graceful degradation without a provider.
  - Live Postgres `pgvector` migration + query check if Docker/Postgres is available (otherwise explicitly mark Postgres HNSW index as partially verified).

---

### A8 — Evaluation Harness, Labeled Synthetic Dataset & Measured Report
- **ID:** `A8` | **Priority:** `P1` | **Status:** `PENDING`
- **Dependencies:** `A4`, `A5`, `A7` (optional for search eval)
- **Files likely touched:**
  - `data/eval/manifest.json` (new: ground-truth labels for all synthetic eval documents)
  - `data/eval/files/` (new: synthetic generated invoices, receipts, spreadsheets, scanned/noisy images, corrupted files, math-error invoices, duplicate pairs)
  - `scripts/generate_eval_dataset.py` (new: deterministic synthetic dataset generator)
  - `scripts/run_evaluation.py` (new: CLI runner computing field-level precision/recall/exact-match accuracy, numeric accuracy, line-item F1, per-type processing latency p50/p95, pipeline success/partial/failure rates, and validation rule accuracy)
  - `docs/evaluation-report.md` (new: actual measured outputs with date, provider/model, dataset size, and explicit separation of **pipeline metrics** vs **live AI extraction accuracy**)
  - `backend/tests/test_evaluation_harness.py` (new: verifies evaluator metric calculations on known inputs)
- **Scope / What changes:**
  1. Generate a deterministic, synthetic labeled benchmark dataset in `data/eval/` (~25–30 cases): clean digital PDFs (single & multi-page), synthetic scanned/noisy PNG/JPG receipts (with known text), multi-sheet XLSX & CSV invoices, arithmetic-mismatch invoices, missing-field invoices, duplicate invoice pairs, and corrupted/empty files.
  2. Build `scripts/run_evaluation.py` that runs the real ingestion -> extraction -> validation pipeline against `data/eval/manifest.json` and writes JSON + Markdown summary metrics.
  3. Enforce strict metric honesty:
     - When run without a live LLM API key (e.g. offline ingestion/validation harness), output is explicitly labelled **"Ingestion & Validation Pipeline Benchmark (No Live LLM)"** — never AI extraction accuracy.
     - When run with a user-supplied live Gemini or OpenAI API key (Manual Gate M1), record actual measured field-level extraction accuracy, provider/model name, latency per document type, and failure breakdown in `docs/evaluation-report.md`.
- **Acceptance criteria:**
  - `python scripts/generate_eval_dataset.py` reproduces the full `data/eval/` dataset deterministically.
  - `python scripts/run_evaluation.py --help` and dry/pipeline run execute cleanly and emit verifiable metrics.
  - `docs/evaluation-report.md` contains ONLY actual measured results from executed runs, clearly citing command, date, environment, dataset count, and provider/model.
- **Verification:**
  - `backend/tests/test_evaluation_harness.py` unit-testing metric scoring math (exact match, numeric tolerance, failure rate).
  - Actual execution of `scripts/run_evaluation.py` (pipeline run immediately; live LLM run once user supplies API key in Manual Gate M1).

---

### A9 — Large-Document Path (Caps, Multi-Page TIFF, Chunking/Selection, Benchmarks)
- **ID:** `A9` | **Priority:** `P1` | **Status:** `PENDING`
- **Dependencies:** `A1`, `A4`
- **Files likely touched:**
  - `backend/documind/settings.py` (configurable caps: `MAX_PDF_PAGES`, `MAX_OCR_PAGES`, `MAX_SPREADSHEET_ROWS`, `MAX_SPREADSHEET_COLS`, `MAX_SPREADSHEET_CELLS`, `MAX_IMAGE_PIXELS`, `MAX_LLM_INPUT_CHARS`, stage timeouts)
  - `backend/apps/ingestion/image_parser.py` (multi-page TIFF frame iteration via `ImageSequence.Iterator` / `seek()`, accurate `page_count`, per-frame `PageExtraction`)
  - `backend/apps/ingestion/pdf_parser.py` (page cap enforcement, fast table-extraction gating/budgeting so `pdfplumber` does not bottleneck huge PDFs, per-page OCR cap & `PARTIAL_SUCCESS` reporting)
  - `backend/apps/ingestion/spreadsheet_parser.py` (sheet/row/col/cell caps with clear truncation/error reporting)
  - `backend/apps/extraction/page_selector.py` (new: page-relevance scoring + chunked/windowed text assembly preserving `[PAGE N]` markers and `evidence_pages` metadata for large multi-page documents)
  - `backend/apps/extraction/llm_client.py` & `backend/apps/documents/tasks.py` (integrate page selection/chunking, per-stage soft timeouts)
  - `scripts/benchmark_large_docs.py` (new: generates & benchmarks a 100+ page digital PDF and multi-page scanned PDF, plus honest 1000-page cost/time/memory projection)
  - `backend/tests/test_large_documents.py` (new)
  - `docs/architecture.md` (document large-document strategy and honest 1000-page envelope)
- **Scope / What changes:**
  1. Fix multi-page TIFF handling in `ImageParser`: iterate all frames (up to `MAX_TIFF_FRAMES` / `MAX_OCR_PAGES`), OCR each frame, populate per-frame `PageExtraction`, and set real `metadata.page_count`.
  2. Enforce configurable safety caps (page count, OCR page budget, spreadsheet rows/cols/cells, LLM prompt character budget) with clear user-facing error or `PARTIAL_SUCCESS` warnings.
  3. Implement `page_selector.py` so documents exceeding `MAX_LLM_INPUT_CHARS` select the highest-signal financial pages (invoice headers, totals, line-item tables, first/last pages) or chunk cleanly, tagging each segment with `[PAGE N]` and capturing page references for evidence grounding.
  4. Avoid running `pdfplumber` unconditionally across 100+ pages when PyMuPDF text is sufficient or beyond a configurable table-page threshold.
  5. Run `scripts/benchmark_large_docs.py` on a real generated 100+ page digital PDF and multi-page scanned PDF (with stub or real OCR if installed) and document actual measured timings, peak RSS memory, and honest extrapolation for 1000 pages (CPU vs GPU OCR, Celery timeouts, upload size tradeoffs).
- **Acceptance criteria:**
  - Multi-page TIFF (3 frames) extracts text from all 3 frames and reports `page_count == 3`.
  - Oversized PDF / spreadsheet exceeding configured caps fails or truncates cleanly with structured error/warning (no OOM or silent hang).
  - A 100+ page digital PDF routes bounded text (`<= MAX_LLM_INPUT_CHARS`) with `[PAGE N]` markers to `LLMExtractionClient` and completes within seconds.
  - Measured benchmark numbers and honest 1000-page cost analysis recorded in `docs/architecture.md` / `docs/evaluation-report.md`.
- **Verification:**
  - `backend/tests/test_large_documents.py` (multi-page TIFF test, cap-enforcement tests, 120-page synthetic PDF ingestion + page-selection test).
  - Execute `python scripts/benchmark_large_docs.py` and record raw timing + memory output in `UPDATE_PLAN.md`.

---

### A10 — Upload & Parser Hardening
- **ID:** `A10` | **Priority:** `P1` | **Status:** `PENDING`
- **Dependencies:** `A1`, `A9`
- **Files likely touched:**
  - `backend/apps/ingestion/file_security.py` (new: magic-byte content sniffer, extension-to-signature matching, XLSX zip-bomb / uncompressed-size ratio guard)
  - `backend/apps/documents/serializers.py` (`DocumentUploadSerializer` calling magic-byte validator)
  - `backend/apps/ingestion/image_parser.py` (`Image.MAX_IMAGE_PIXELS` guard, explicit pixel count check before decode, `ImageOps.exif_transpose()` for EXIF orientation)
  - `backend/apps/ingestion/spreadsheet_parser.py` (zip-bomb inspection before `openpyxl.load_workbook`, robust CSV encoding detection + delimiter fallback + `csv.field_size_limit` guard)
  - `backend/tests/test_upload_hardening.py` (new)
- **Scope / What changes:**
  1. Magic-byte content sniffing in `DocumentUploadSerializer` matching binary headers against claimed extension (`%PDF-` for `.pdf`, PNG/JPEG/TIFF signatures for images, `PK\x03\x04` + OOXML workbook entry for `.xlsx`, OLE2 `D0 CF 11 E0` for `.xls`, valid text/UTF-8 check rejecting binary executables disguised as `.csv`/`.txt`).
  2. XLSX zip-bomb protection: inspect `zipfile.ZipFile` entries before opening with `openpyxl`, enforcing max uncompressed size (e.g., 100 MB), max compression ratio (e.g., 100:1), and max entry count.
  3. Image decompression-bomb protection: check dimensions before full pixel decode, enforce `MAX_IMAGE_PIXELS` (e.g., 25M pixels), and apply `ImageOps.exif_transpose()` so rotated phone-captured receipts OCR upright.
  4. CSV hardening: bounded `csv.field_size_limit`, improved encoding detection (UTF-8-SIG, UTF-8, UTF-16, Windows-1252, Latin-1) without silently mangling binary garbage, and deterministic delimiter fallback.
- **Acceptance criteria:**
  - Uploading a `.exe`/random binary renamed to `.pdf` or `.png` is rejected with HTTP `400` and clear mismatch error.
  - Crafted zip-bomb `.xlsx` (high uncompressed ratio) is rejected cleanly before `openpyxl` expands it.
  - Oversized pixel-dimension image is rejected cleanly (`CORRUPTED`/`FAILED` or `400`) without consuming gigabytes of RAM.
  - Rotated EXIF JPEG is normalized upright before OCR.
- **Verification:**
  - `backend/tests/test_upload_hardening.py` testing spoofed extensions, zip-bomb `.xlsx`, high-pixel header bomb, EXIF-rotated JPEG, and UTF-16/semicolon/malformed CSVs.

---

### A11 — Processing History, Integrity & Validation Dismissal
- **ID:** `A11` | **Priority:** `P1` | **Status:** `PENDING`
- **Dependencies:** `A2`, `A3`, `A9`
- **Files likely touched:**
  - `backend/apps/documents/models.py` + new migration:
    - `ProcessingJob` (or `ProcessingAttempt`) model: `id`, `document` FK, `attempt_number`, `celery_task_id`, `status`, `current_stage` (`QUEUED`/`INGESTING`/`EXTRACTING`/`VALIDATING`/`EMBEDDING`/`COMPLETED`/`FAILED`), `stage_timings_ms` JSON, `error_code`, `error_message`, `started_at`, `finished_at`
    - `Document.content_hash` (SHA-256 hex, indexed)
    - `InvoiceExtraction.normalized_supplier` & `normalized_invoice_number` (or documented normalized unique/race handling)
  - `backend/apps/documents/tasks.py` (create/update `ProcessingJob` per run with stage timings & Celery task ID; preserve `DocumentStatus.PARTIAL_SUCCESS` when ingestion returns `PARTIAL_SUCCESS` instead of collapsing to `SUCCESS`; race-safe duplicate-invoice handling)
  - `backend/apps/documents/views.py` & `serializers.py`:
    - Expose `content_hash`, `duplicate_of_document_id` warning on upload, latest `processing_job` / `processing_history`
    - New endpoint: `POST /api/documents/{id}/validation-errors/{error_id}/dismiss/` (and optional restore/undismiss) recording an immutable `AuditLog(action="DISMISS_WARNING")` and recomputing `Document.validation_status`
    - New endpoint (B3 prerequisite): `GET /api/documents/{id}/file/` authenticated original-file download/inline stream with strict `Content-Disposition` / `X-Content-Type-Options: nosniff` and `page_texts` / page-level evidence exposure in `DocumentDetailSerializer`
  - `backend/tests/test_processing_history.py` (new)
  - `frontend/src/services/api.ts`, `frontend/src/types/document.ts`, `frontend/src/components/review/ValidationFindingsList.tsx` (basic dismiss API wiring; full UX polish in `B3`)
- **Scope / What changes:**
  1. Add `ProcessingJob` model tracking every processing attempt, Celery task ID, active stage, per-stage timings (`ingestion_ms`, `extraction_ms`, `validation_ms`, `embedding_ms`), and structured error codes.
  2. Compute SHA-256 `content_hash` on upload to detect exact duplicate files (flagging in metadata/warning while allowing controlled handling).
  3. Preserve `ExtractionStatus.PARTIAL_SUCCESS` -> `DocumentStatus.PARTIAL_SUCCESS` end to end (API, serializers, frontend status handling).
  4. Harden duplicate-invoice detection: normalize `(supplier_name, invoice_number)` (lowercased, collapsed whitespace, stripped punctuation) and serialize/lock check or add indexed normalized fields with documented race handling so concurrent workers do not miss duplicates.
  5. Expose `POST /api/documents/{id}/validation-errors/{error_id}/dismiss/` with `reason`, creating an immutable `AuditLog` entry, recalculating `validation_status`, and wiring the action in the Review Workbench.
  6. Expose authenticated `GET /api/documents/{id}/file/` (and page-level text map in document metadata/detail) so `B3` can render the original PDF/image/spreadsheet securely without opening `MEDIA_ROOT` publicly.
- **Acceptance criteria:**
  - Every processed/reprocessed document has an ordered `processing_jobs` history with stage timings and task ID.
  - Uploading identical file bytes populates `content_hash` and flags duplicate-file metadata.
  - A document with `ExtractionStatus.PARTIAL_SUCCESS` ends with `Document.status == PARTIAL_SUCCESS` (not `SUCCESS`).
  - Dismissing a `ValidationError` via API updates `is_dismissed=True`, sets `dismissed_by`/`dismissed_at`, writes `AuditLog`, and updates `Document.validation_status` if no active errors remain.
  - `GET /api/documents/{id}/file/` returns `401` unauthenticated, `403` non-auditor, `200` with correct `Content-Type` for authorized auditor.
- **Verification:**
  - `backend/tests/test_processing_history.py` covering `ProcessingJob` lifecycle, `PARTIAL_SUCCESS` preservation, SHA-256 duplicate detection, normalized duplicate-invoice detection, validation dismissal + audit log, and authenticated file serving.

---

### A12 — Security & Operations Hardening
- **ID:** `A12` | **Priority:** `P1` | **Status:** `PENDING`
- **Dependencies:** `A1`, `A4`, `A11`
- **Files likely touched:**
  - `backend/requirements.txt` (add `django-cors-headers` pinned)
  - `backend/documind/settings.py` (default `DEBUG=False` or explicit `DJANGO_ENV=local` dev toggle; fail-fast on default Postgres password `"postgres"` when `DEBUG=False`; DRF `DEFAULT_THROTTLE_CLASSES` & scoped rates for `login`, `upload`, `reprocess`; CORS allowlist via `CORS_ALLOWED_ORIGINS`; structured JSON logging formatter with request/document/job correlation IDs)
  - `backend/apps/documents/throttles.py` (new: `LoginRateThrottle`, `UploadRateThrottle`, `ReprocessRateThrottle`)
  - `backend/apps/documents/middleware.py` (new: `CorrelationIdMiddleware` injecting `X-Request-ID` into response and log context)
  - `backend/apps/documents/auth_views.py` (apply `LoginRateThrottle`; enhance `HealthCheckView` with `/api/health/` liveness + `/api/health/deep/` or authenticated deep checks for DB, Redis broker, Celery worker ping, and LLM config status; optionally support `httpOnly` refresh cookie — see Open Question 3)
  - `backend/apps/extraction/llm_client.py` (move Gemini API key from URL query `?key=...` to `x-goog-api-key` HTTP header)
  - `backend/apps/documents/views.py` (apply upload/reprocess throttles, log correlation IDs)
  - `frontend/src/services/api.ts` (update auth transport if `httpOnly` cookie chosen, or document CSP/mitigation if `localStorage` retained)
  - `backend/tests/test_security_hardening.py` (expand tests)
  - `docs/architecture.md` & `.env.example` (document security posture and token storage decision)
- **Scope / What changes:**
  1. Move Gemini API key from URL query parameter to `x-goog-api-key` request header in `GeminiProvider.generate()` so keys never leak in proxy/access logs or tracebacks.
  2. Add DRF throttling (`AnonRateThrottle`, `UserRateThrottle`, plus dedicated `LoginRateThrottle`, `UploadRateThrottle`, `ReprocessRateThrottle`), configurable via env vars and cleanly disableable in non-throttle unit tests.
  3. Fail-fast config hardening when `DEBUG=False`: require non-default `DJANGO_SECRET_KEY`, require explicit `DJANGO_ALLOWED_HOSTS` (no wildcard), and require non-default `DB_PASSWORD` when using PostgreSQL. Default `DJANGO_DEBUG` to `False` (with `.env.example` setting `DJANGO_DEBUG=True` for local dev).
  4. Add `django-cors-headers` configured via `CORS_ALLOWED_ORIGINS` (strict allowlist, no wildcard with credentials).
  5. Token storage decision (Open Question 3): Recommended default — migrate JWT refresh token (or access+refresh) to `httpOnly; SameSite=Lax; Secure (prod)` cookies with CSRF protection, keeping access token in memory only; if user prefers keeping `localStorage` for SPA simplicity, explicitly document the trade-off, shorten access token lifetime (15 min), and add strict CSP headers.
  6. Deep health check endpoint (`GET /api/health/` lightweight public liveness; `GET /api/health/ready/` or `?deep=true` for authenticated operators reporting DB, Redis, Celery worker availability, and LLM/embedding provider configuration state without leaking secrets).
  7. Structured logging with `request_id`, `document_id`, and `job_id` context fields.
- **Acceptance criteria:**
  - `GeminiProvider` sends `x-goog-api-key` header and URL contains no `?key=`.
  - Exceeding login/upload/reprocess throttle limits returns `429 Too Many Requests`.
  - Starting with `DEBUG=False` and `DB_ENGINE=postgresql` + default `DB_PASSWORD=postgres` raises `ImproperlyConfigured`.
  - CORS headers match `CORS_ALLOWED_ORIGINS` allowlist only.
  - Deep health endpoint accurately reports DB/Redis/worker/LLM status.
  - Logs include structured `request_id` / `document_id` / `job_id`.
- **Verification:**
  - Expanded `backend/tests/test_security_hardening.py` testing header-based Gemini auth, 429 throttling on login/upload/reprocess, fail-fast settings validation, CORS headers, deep health response, and correlation ID header propagation.

---

### A13 — Backend & Frontend Performance Pass
- **ID:** `A13` | **Priority:** `P2` | **Status:** `PENDING`
- **Dependencies:** `A1`, `A11`
- **Files likely touched:**
  - `backend/apps/documents/views.py` (new `GET /api/documents/stats/` endpoint with single aggregated SQL query; slim action-scoped querysets so `list` and `status` do NOT prefetch `extraction__line_items`, `validation_errors`, `audit_logs`)
  - `backend/apps/documents/search.py` (verify zero N+1 queries during snippet generation + serialization)
  - `frontend/src/services/api.ts` (switch `getDashboardMetrics()` from 5 parallel list requests to 1 `GET /api/documents/stats/` request with accurate `queued`, `processing`, `verified`, `needsReview`, `processingFailed`, `validationFailed` counts)
  - `frontend/src/types/document.ts`
  - `frontend/src/App.tsx` (React `lazy()` + `Suspense` route/view-level code splitting)
  - `backend/tests/test_performance.py` (new: `assertNumQueries` bounds for list, status, stats, and search)
- **Scope / What changes:**
  1. Add `GET /api/documents/stats/` computing all counts in a single `Document.objects.aggregate(...)` query (`total`, `queued`, `processing`, `success`, `partial_success`, `failed`, `verified`, `needs_review`, `validation_failed`, `pending_validation`).
  2. Scope `DocumentViewSet.get_queryset()` by `self.action`:
     - `status`: `only("id", "status", "validation_status", "error_message", "updated_at")` (zero joins/prefetches).
     - `list`: `select_related("extraction")` only if needed (no `line_items`, `validation_errors`, or `audit_logs` prefetches).
     - `retrieve`: full `select_related` + `prefetch_related`.
  3. Audit `search_documents_service` with `assertNumQueries` to confirm zero N+1 queries across a 20-document result page.
  4. Split frontend views (`BatchUploadView`, `ReviewWorkbenchView`, `ReconciliationView`, `SearchView`, `DashboardOverview`) via `React.lazy` + `Suspense` so initial JS bundle drops well below the baseline ~440 kB single chunk.
- **Acceptance criteria:**
  - `GET /api/documents/stats/` executes in `<= 2` DB queries (auth + 1 aggregate) and separates pipeline `FAILED`/`QUEUED`/`PROCESSING` from `validation_status`.
  - `GET /api/documents/` (list) and `GET /api/documents/{id}/status/` execute in bounded query counts (`<= 4` and `<= 2` queries respectively) regardless of row count.
  - `search_documents_service` query count is constant (`O(1)`) as result count grows from 5 to 20.
  - `npm run build` outputs multiple split chunks with a significantly smaller entry chunk.
- **Verification:**
  - `backend/tests/test_performance.py` using Django's `assertNumQueries`.
  - `npm run build` chunk size report recorded in `UPDATE_PLAN.md` (before vs after).

---

## 3. Part B — REDESIGN Plan (Visual & Operator UX)

> **Rule:** Part B is strictly visual/UX redesign. Any backend capability a screen requires is explicitly declared under **Backend Upgrade Dependencies** — never smuggled into a UI commit.

---

### B1 — Design Foundations (Theme Tokens, Typography, Color Semantics, Motion & Focus)
- **ID:** `B1` | **Priority:** `P1` | **Status:** `PENDING`
- **Dependencies:** `A6` (and completed P0 blockers `A1–A6`)
- **Screens / components touched:**
  - `frontend/src/index.css`
  - `frontend/tailwind.config.js`
  - `frontend/src/hooks/useTheme.ts` (new: light/dark/system theme state persisted in `localStorage`, toggled on `<html>` class)
  - `frontend/src/components/ui/Badge.tsx`, `Button.tsx`, `Card.tsx`, `ProgressBar.tsx`, `Toast.tsx`
  - `frontend/src/components/layout/Navbar.tsx` (theme toggle control)
- **Recorded Design Decisions (locked before any screen redesign):**
  1. **Theme strategy:** First-class **Light** (default for high-density financial auditing — crisp slate/white paper surfaces, high legibility for document review) AND **Dark** theme via CSS custom properties (`--surface-canvas`, `--surface-card`, `--surface-elevated`, `--border-subtle`, `--text-primary`, `--text-secondary`, `--text-muted`, `--accent-primary`) mapped to Tailwind semantic utilities.
  2. **Typography scale:** Minimum body text `14px` (`text-sm`), secondary labels/captions `13px` (`text-[13px]`), tabular numerals (`tabular-nums`) for all monetary amounts, quantities, and dates; zero `10px–11px` body/control copy.
  3. **Status & severity semantics (never color alone):** Every status/severity pill pairs an explicit icon + clear label + high-contrast surface/border:
     - `VERIFIED` / `SUCCESS`: CheckCircle2 + Emerald
     - `NEEDS_REVIEW` / `WARNING` / `PARTIAL_SUCCESS`: AlertTriangle + Amber
     - `FAILED` / `ERROR`: XOctagon + Rose/Red
     - `QUEUED` / `PROCESSING`: Clock / Loader2 + Indigo/Blue
     - `MOCK / DEMO`: FlaskConical + Violet/Amber dashed outline
  4. **Focus & motion:** Consistent `focus-visible:ring-2 focus-visible:ring-brand-500 focus-visible:ring-offset-2` across every interactive control; honor `@media (prefers-reduced-motion: reduce)` by disabling pulse/spin transitions or falling back to static indicators.
  5. **Spacing & density:** 4px/8px grid, generous 16–24px card padding, clear 3-level visual hierarchy (page header -> primary workspace -> inspector/secondary drawer).
- **Before / After intent:**
  - *Before:* Hardcoded dark-only `bg-slate-950` classes scattered across every component, pervasive `text-[10px]`/`text-xs` body text, inconsistent focus outlines, color-reliant pills.
  - *After:* Tokenized Light + Dark design system with readable 14px+ body text, tabular financial numbers, icon+text status semantics, and consistent keyboard focus rings.
- **Acceptance criteria:**
  - Light and Dark themes switch cleanly without flash or broken contrast on core UI primitives (`Badge`, `Button`, `Card`, `ProgressBar`, `Toast`, `Navbar`).
  - Zero body/data text below 13px in updated primitives.
  - Reduced-motion media query disables non-essential animations.
- **Verification:**
  - Unit tests for `useTheme` and token/status mapping helpers; `npm run build` + `npm run lint`; manual visual check + Light & Dark screenshots of core UI primitives.

---

### B2 — Operator-First Information Architecture & URL Routing
- **ID:** `B2` | **Priority:** `P1` | **Status:** `PENDING`
- **Dependencies:** `B1`, `A13` (accurate stats endpoint)
- **Backend Upgrade Dependencies:**
  - Optional bulk-action endpoint (`POST /api/documents/bulk-action/` for bulk approve/flag) — either implemented as a small prerequisite before B3 or scoped into B3's backend prereq (`A11b` / `B3-prereq`).
- **Screens / components touched:**
  - `frontend/package.json` (lightweight routing: either `react-router-dom` or minimal History API router — see Open Question 4; recommended: `react-router-dom`)
  - `frontend/src/App.tsx`
  - `frontend/src/components/layout/Sidebar.tsx`, `Navbar.tsx`, `AppLayout.tsx`
  - `frontend/src/views/DashboardOverview.tsx` -> refactored into **Needs Review Inbox** home screen (`/inbox` or `/`) + compact pipeline health strip
  - `frontend/src/views/DocumentsListView.tsx` (new: full filterable `/documents` table)
  - `frontend/src/views/ModulePlaceholderView.tsx` (remove unused placeholder once all routes are real)
- **Before / After intent:**
  - *Before:* `useState('dashboard')` hides navigation from the URL so refreshing loses the active document; home screen emphasizes vanity metric cards and only 5 recent rows; Sidebar still shows `TASK-016/018/019` tags.
  - *After:* **"Needs Review" Inbox** is the default landing view (`/`) showing actionable flagged/failed documents first with compact truthful queue counts (`Queued`, `Processing`, `Needs Review`, `Failed`, `Verified`), followed by clean routes: `/upload`, `/documents`, `/documents/:id` (deep-linkable, refresh-safe review workbench), `/reconcile`, `/reconcile/:id`, `/search`.
- **Acceptance criteria:**
  - Navigating to `/documents/<uuid>` and hitting browser Refresh loads that exact document directly after auth check.
  - Browser Back/Forward navigates views cleanly.
  - Sidebar removes internal `TASK-0xx` tags and highlights the active route.
  - Home screen surfaces actionable "Needs Review / Failed" queue immediately above the fold using the single `GET /api/documents/stats/` call.
- **Verification:**
  - Frontend routing & navigation tests; manual verification of deep-link reload, back/forward history, and unauthenticated redirect back to intended URL after login; desktop screenshots (Light & Dark).

---

### B3 — Review Workbench Redesign (Original Viewer, Evidence Jump, Inline Edit, Shortcuts & Bulk Actions)
- **ID:** `B3` | **Priority:** `P1` | **Status:** `PENDING`
- **Dependencies:** `B1`, `B2`, `A4` (mock badge), `A9` (page markers), `A11` (authenticated `/file/` endpoint + validation dismissal endpoint)
- **Explicit Backend Upgrade Dependencies (must be verified/complete before B3 UI work):**
  1. `GET /api/documents/{id}/file/` authenticated file stream (delivered in `A11`).
  2. Page-level text / evidence page-number metadata stored on `Document` / `InvoiceExtraction` (delivered in `A9` & `A11`).
  3. Validation finding dismiss endpoint `POST /api/documents/{id}/validation-errors/{error_id}/dismiss/` (delivered in `A11`).
  4. Approve / Flag / Bulk Review endpoint (`POST /api/documents/{id}/review-decision/` and `POST /api/documents/bulk-review/` recording `AuditLog` entries for `APPROVE` / `FLAG`) — **must be added as a small, explicit backend prerequisite (`B3-BE`) before the B3 UI commit**.
- **Screens / components touched:**
  - `frontend/src/views/ReviewWorkbenchView.tsx`
  - `frontend/src/components/review/DualPaneViewer.tsx`
  - `frontend/src/components/review/SourceDocumentPane.tsx` (render actual PDF via `<iframe/object>` or `pdfjs-dist` canvas per page, zoomable image viewer for PNG/JPG/TIFF, structured table grid for XLSX/CSV, plus "Extracted Text" tab with verbatim evidence highlights)
  - `frontend/src/components/review/StructuredExtractionPane.tsx`, `HeaderEntitiesCard.tsx`, `LineItemsTable.tsx` (inline edit with dirty-state indicator, required/suggested correction reason, undo/reset)
  - `frontend/src/components/review/ValidationFindingsList.tsx` (grouped by `ERROR` -> `WARNING` -> `INFO` with inline Dismiss + reason + audit link)
  - `frontend/src/components/review/ReviewWorkspaceHeader.tsx` (next/prev queue nav, Approve/Flag actions, mock-data warning banner)
  - `frontend/src/hooks/useDocumentReview.ts` (keyboard shortcuts: `j`/`k` or `Alt+Arrow` next/prev doc, `a` approve, `f` flag, disabled when focused in inputs)
  - Inbox view (`DashboardOverview.tsx`) for bulk Approve / Flag selection bar.
- **Before / After intent:**
  - *Before:* Source pane only displays raw OCR text (`<pre>`), cannot view the actual PDF/image/spreadsheet, validation findings are read-only, and operators cannot approve/flag via keyboard or in bulk.
  - *After:* Split-pane workbench showing the real document (PDF page viewer / zoomable image / spreadsheet grid) beside editable structured fields; clicking an evidence chip jumps to the cited page/quote; grouped validation findings support audited dismiss/accept; keyboard shortcuts and inbox bulk actions accelerate review.
- **Acceptance criteria:**
  - Original PDF, image, and CSV/XLSX documents render directly inside `SourceDocumentPane` via authenticated fetch/blob URL (no leaked token in URL).
  - Clicking a field's evidence badge switches to / highlights the matching page and quote.
  - Editing any field displays dirty state, prompts for reason, saves via `POST /correct/`, and refreshes validation findings + audit trail.
  - Dismissing a validation finding persists via API and updates status live.
  - Keyboard shortcuts work without interfering with text inputs; bulk approve/flag from inbox updates selected documents and logs audit records.
- **Verification:**
  - Backend tests for `B3-BE` approve/flag/bulk endpoints; frontend tests for workbench dirty-state, evidence jump, dismissal, keyboard shortcut gating, and bulk selection; manual walkthrough + Light/Dark screenshots of PDF, image, and spreadsheet review.

---

### B4 — Upload & Queue Redesign
- **ID:** `B4` | **Priority:** `P1` | **Status:** `PENDING`
- **Dependencies:** `B1`, `B2`, `A2` (working retry), `A3` (safe broker-down error), `A10` (upload validation), `A11` (`ProcessingJob` stage progress)
- **Screens / components touched:**
  - `frontend/src/views/BatchUploadView.tsx`
  - `frontend/src/components/upload/Dropzone.tsx`
  - `frontend/src/components/upload/QueueTable.tsx`, `QueueItemRow.tsx`, `QueueSummaryCards.tsx`, `QueueToolbar.tsx`
  - `frontend/src/hooks/useUploadQueue.ts`
- **Before / After intent:**
  - *Before:* Queue shows generic `PROCESSING` with no stage visibility, retry on failed jobs silently stalled (P0-2), and cancel vs remove semantics are ambiguous.
  - *After:* Clear drag-drop zone with immediate per-file extension/size pre-checks, live backend stage badges (`Queued -> Ingesting/OCR -> Extracting -> Validating`), isolated per-file failure reasons with working one-click Retry (`A2`), and explicit Cancel Upload (aborts XHR) vs Remove from Queue (clears list item without deleting processed record) actions.
- **Acceptance criteria:**
  - Oversized or unsupported files fail pre-check before hitting the network with actionable feedback.
  - Active jobs display real stage progress polled from `GET /api/documents/{id}/status/`.
  - One failing file never blocks sibling uploads; Retry actually re-runs the backend job to completion.
  - Cancel aborts in-flight XHR cleanly; Remove clears only UI queue state with clear copy.
- **Verification:**
  - Frontend tests (`upload_queue.test.ts`, `upload_scenarios.test.ts`) covering pre-checks, stage display, partial failure isolation, retry, and cancel/remove; manual batch-upload test + screenshots.

---

### B5 — Search & Reconciliation Redesign
- **ID:** `B5` | **Priority:** `P1` | **Status:** `PENDING`
- **Dependencies:** `B1`, `B2`, `A7` (semantic/hybrid search API)
- **Screens / components touched:**
  - `frontend/src/views/SearchView.tsx`
  - `frontend/src/components/search/SearchBar.tsx`, `SearchFiltersBar.tsx`, `SearchResultCard.tsx`
  - `frontend/src/hooks/useDocumentSearch.ts`
  - `frontend/src/views/ReconciliationView.tsx`
  - `frontend/src/components/reconciliation/DualDocumentSelector.tsx`, `FieldComparisonMatrix.tsx`, `LineItemsReconciliationTable.tsx`, `DiscrepancyFindingsList.tsx`, `ReconciliationSummaryBanner.tsx`, `ReconciliationHistoryDrawer.tsx`
- **Before / After intent:**
  - *Before:* Search supports keyword-only queries with static filter dropdowns; reconciliation comparison matrix is visually dense in dark-only styling with subtle diff contrast.
  - *After:* Search features a clear `Hybrid / Keyword / Semantic` mode toggle (disabled with tooltip when semantic search is unconfigured), removable active-filter chips, and result cards highlighting matched-field badges + safe snippets; Reconciliation emphasizes side-by-side field diffs with delta badges, an inline tolerance control (`$0.01`, `$0.05`, custom), and one-click deep links to review either document.
- **Acceptance criteria:**
  - Search mode toggle switches query parameter cleanly and reflects `degraded_reason` if semantic provider is absent.
  - Every active filter renders as a removable chip with "Clear all".
  - Reconciliation clearly distinguishes `MATCH`, `WARNING`, `DISCREPANCY`, and `MISSING` with icons + delta values, and re-running with updated tolerance persists and refreshes results.
- **Verification:**
  - Frontend tests (`search_service.test.ts`, `reconciliation_matching.test.ts`, `reconciliation_workflow.test.ts`); manual verification of keyword/semantic toggle, filter chips, and PDF-vs-Excel reconciliation + Light/Dark screenshots.

---

### B6 — Accessibility & Responsive Polish Pass
- **ID:** `B6` | **Priority:** `P2` | **Status:** `PENDING`
- **Dependencies:** `B1`, `B2`, `B3`, `B4`, `B5`
- **Screens / components touched:**
  - All views & layout components across `frontend/src/views/` and `frontend/src/components/`
  - `frontend/src/components/ui/EmptyState.tsx`, `ErrorBanner.tsx`, `OfflineBanner.tsx` (new or consolidated)
- **Before / After intent:**
  - *Before:* Only ~19 ARIA attributes app-wide, desktop-wide assumptions, uneven empty/error/offline states, unverified contrast.
  - *After:* Complete keyboard-only operation across login -> upload -> inbox -> review -> correct -> reconcile -> search, proper ARIA landmarks/roles/live regions, WCAG AA contrast in both Light and Dark themes, usable layouts at `1024px` and narrow/mobile widths (`<= 768px`), and consistent empty, loading, error, and offline banners on every screen.
- **Acceptance criteria:**
  - Full keyboard-only walkthrough (`Tab`, `Shift+Tab`, `Enter`, `Space`, `Esc`) completes Upload -> Review -> Correct with visible focus indicator at every step.
  - Contrast check confirms >= 4.5:1 for normal text and >= 3:1 for large text/UI controls in both Light and Dark themes.
  - No horizontal overflow or clipped primary actions at `1024px` and `390px`/`768px` viewports.
  - Every view renders dedicated Loading, Empty, Error (with Retry), and Backend-Offline states.
- **Verification:**
  - Automated frontend suite + `oxlint` (`0` errors, `0` warnings target) + `npm run build`.
  - Manual accessibility & responsive checklist executed and logged with viewport screenshots (1440px, 1024px, narrow) in both themes.

---

## 4. Unified Execution Order

Submission blockers (`A1–A6`) come strictly first so the repo is installable, bug-free, truthful, and runnable before adding new capabilities (`A7–A13`) or redesigning the UI (`B1–B6`).

| Step | ID | Type | Title | Key Gate / Rationale |
| :---: | :---: | :---: | :--- | :--- |
| 1 | **A1** | Code (`P0`) | Fix fresh install, pin deps & repair CI | Unblocks `manage.py check`, `migrate`, and CI |
| 2 | **A2** | Code (`P0`) | Fix failed-job reprocessing end to end | Fixes silent retry failure (P0-2) |
| 3 | **A3** | Code (`P0`) | Safe enqueue on broker failure | Eliminates 500 + orphan `QUEUED` rows (P0-3) |
| 4 | **A4** | Code (`P0`) | Neutralize mock fabrication + prod guard | Stops silent fake invoices (P0-4) |
| 5 | **A5** | Code (`P0`) | Submission runnability (README, `.env.example`, Docker, seed, samples, walkthrough script) | Makes project runnable by any evaluator (G3) |
| 6 | **A6** | Docs (`P0`) | Honest docs alignment pass | Removes stale/overclaimed docs (G5) — **Submission Minimum Viable Gate** |
| 7 | **A7** | Code (`P1`) | Real semantic search (`pgvector` + hybrid ranking) | Closes Task 5 gap (G1) |
| 8 | **M1** | **MANUAL (User)** | Provide live LLM & embedding API key(s) in local `.env` for real evaluation run | Only the user can supply credentials |
| 9 | **A8** | Code+Eval (`P1`) | Evaluation harness, synthetic dataset & measured `docs/evaluation-report.md` | Closes Task 7 / Deliverable 7 (G2) with real numbers |
| 10 | **A9** | Code (`P1`) | Large-document path (caps, multi-page TIFF, page selection, 100+ page benchmark) | Closes G4 & TIFF gap in G6 |
| 11 | **A10** | Code (`P1`) | Upload & parser hardening (magic bytes, zip-bomb, pixel cap, EXIF, CSV) | Closes remaining G6 security/robustness gaps |
| 12 | **A11** | Code (`P1`) | Processing history, content hash, `PARTIAL_SUCCESS`, dismissal API & `/file/` stream | Closes G7 and supplies backend prereqs for B3/B4 |
| 13 | **A12** | Code (`P1`) | Security & ops hardening (throttling, Gemini header, CORS, fail-fast, deep health, logs) | Closes G8 |
| 14 | **A13** | Code (`P2`) | Performance pass (single stats endpoint, queryset slimming, search N+1, code splitting) | Closes G9 backend/bundle perf bottlenecks before UI overhaul |
| 15 | **B1** | UI (`P1`) | Design foundations (Light/Dark tokens, type scale, status semantics, focus/motion) | Locks design tokens before touching screens |
| 16 | **B2** | UI (`P1`) | Operator-first IA ("Needs Review" inbox home) & URL routing with deep links | Establishes navigation shell and URLs |
| 17 | **B3-BE** | Code (`P1`) | Review decision & bulk-review API endpoints (`approve`/`flag` + audit log) | Explicit backend prerequisite for B3 (not smuggled into UI) |
| 18 | **B3** | UI (`P1`) | Review workbench redesign (real doc viewer, evidence jump, inline edit, dismiss, shortcuts, bulk) | Core operator experience |
| 19 | **B4** | UI (`P1`) | Upload & queue redesign (pre-checks, real stage progress, working retry, cancel/remove) | Aligns upload UX with A2/A3/A11 |
| 20 | **B5** | UI (`P1`) | Search & reconciliation redesign (keyword/semantic toggle, filter chips, diff emphasis) | Aligns search & recon UX with A7 |
| 21 | **B6** | UI (`P2`) | Accessibility & responsive polish pass (ARIA, keyboard-only flow, contrast, viewports, states) | Final polish across all screens |
| 22 | **M2** | **MANUAL (User)** | Record walkthrough video using `docs/walkthrough-script.md` | Only the user can record/narrate video |
| 23 | **M3** | **MANUAL (User)** | Final clean-repo audit, remove temporary zips, push/submit assessment deliverables | Final human sign-off & submission |

> **Deviation note:** Step 17 (`B3-BE`) is split out explicitly between `B2` and `B3` so that the bulk approve/flag and review-decision backend endpoints are reviewed and tested cleanly as a backend change rather than smuggled into the `B3` UI redesign.

---

## 5. Risks & Open Questions (Reply "default" to Accept All Recommendations)

1. **Django version pin (`A1`):** Unpinned `django>=5.0.0` resolved to Django `6.1.4` at baseline, while `README.md` and `docs/architecture.md` specify Django `5.x`.
   - **Recommended default:** Pin to the current **Django 5.2 LTS** (`django==5.2.*`) so the project matches the documented 5.x stack and gets LTS stability (re-running all 381 tests on 5.2 in `A1` to verify zero 6.x-only API usage). *Alternative:* Pin `django==6.1.4` and update docs to `Django 6.x`.

2. **Broker-down upload behavior (`A3`):** When Redis is unreachable during `POST /api/documents/`, should we (a) persist the `Document` as `FAILED` (retryable once Redis returns) and return `503` with `document_id`, or (b) roll back the DB row and delete the uploaded file so nothing is stored?
   - **Recommended default:** **(a) Persist as `FAILED` + return `503` with `document_id` and `retryable: true`**, because it preserves the operator's uploaded document for one-click retry once Redis recovers and guarantees zero orphan `QUEUED` rows.

3. **JWT token storage (`A12`):** Currently access + refresh tokens live in `localStorage` (XSS-exposed if any script runs).
   - **Recommended default:** **Move refresh token to an `httpOnly`, `SameSite=Lax` (`Secure` in prod) cookie and keep the short-lived access token (15 min) in React memory only**, with `/api/auth/refresh/` reading the cookie on page reload. *Alternative:* Keep `localStorage` with 15-min access tokens, documented trade-off, and strict CSP headers (smaller refactor, lower security score).

4. **Frontend routing library (`B2`):** `frontend/package.json` currently has no router dependency.
   - **Recommended default:** Add `react-router-dom` (v7/v6 stable) for clean nested routes, deep links (`/documents/:id`), and redirect-after-login state. *Alternative:* Minimal custom History API hook (zero new dependency, more boilerplate).

5. **Semantic search provider & live evaluation (`A7` & `A8` / `M1`):** Real semantic search and real AI accuracy metrics require an API key (Gemini or OpenAI) unless a local embedding model (`sentence-transformers`) is installed.
   - **Recommended default:** Implement **Gemini + OpenAI REST embedding providers** in `A7` (zero heavy PyTorch bloat, uses the same API key as LLM extraction) + `FakeEmbeddingProvider` for offline CI tests; run `A8` pipeline benchmarks immediately and live AI accuracy evaluation once you provide a Gemini or OpenAI key in local `.env` (`M1`).

6. **Docker & live PostgreSQL availability in this dev environment (`A5`, `A7`):** Local tests currently run on SQLite; live Postgres (`pgvector`) and Docker Compose smoke tests depend on whether Docker/Postgres services are running on your machine.
   - **Recommended default:** Author complete `docker-compose.yml` + Postgres/SQLite-safe migrations and run live Postgres/Docker verification if the daemon is available locally; if not, report exact verification status honestly and mark Postgres-live checks as partially verified until run in Docker/CI.

7. **PDF viewer rendering in `B3`:** Rendering original PDFs with page-jump support can use either (a) `pdfjs-dist` canvas rendering (true page-by-page navigation + exact page jump), or (b) native browser `<iframe src="blob:...">` (`#page=N`, zero extra bundle weight, browser-dependent).
   - **Recommended default:** Start with **authenticated blob URL + native `<object>`/`<iframe>` with `#page=N` + extracted-text evidence pane side-by-side** (zero heavy PDF worker bundle risk), or upgrade to `pdfjs-dist` lazy-loaded chunk if you specifically want canvas-level PDF rendering.

### Key Risks to Watch
- **Test regression during A1/A4:** Existing tests in `test_celery_tasks.py` and `test_document_api.py` may rely on `DOCUMIND_LLM_PROVIDER=mock` or default `DEBUG=True`; we will update only test fixtures where intentional contract changes occur, never weaken assertions.
- **Live LLM & OCR cost/time:** Running live Gemini/OpenAI over ~25–30 synthetic eval documents (`A8`) costs pennies and takes < 2 minutes; running CPU-only EasyOCR on 100+ scanned pages (`A9`) can take several minutes, so the benchmark will measure real per-page timing honestly and extrapolate 1000-page hardware requirements transparently.
- **Scope creep during Part B:** UI redesign touches many files; locking tokens in `B1` and separating `B3-BE` prevents mixed backend/frontend PRs.

---

## 6. Execution Log

*(Updated after each accepted item with status, date, commands run, test outputs, screenshots, and measured metrics.)*

| Item | Status | Date | Summary & Evidence |
| :--- | :--- | :--- | :--- |
| Baseline | VERIFIED | 2026-12-23 | 381/381 backend tests (1 skipped), 116/116 frontend tests, build ok, 0 lint errors; P0-1..P0-4 & G1..G9 logged above. |
| A1 | PARTIALLY_VERIFIED | 2026-12-24 | Added `django.contrib.postgres` to `INSTALLED_APPS`; pinned Django `5.2.20` LTS + runtime deps in `backend/requirements.txt` (added explicit `Pillow==13.0.0` & `numpy==2.4.4`, removed unused `pandas`); split `backend/requirements-dev.txt` (`pytest==9.2.0`, `reportlab==5.1.0`) and `backend/requirements-ocr.txt` (`easyocr==1.7.2`); updated `.github/workflows/ci.yml`; added `backend/tests/test_system_checks.py`. Verified locally (Python 3.14.4, `backend/.venv`): `pip check` clean, `manage.py check` clean (SQLite & PostgreSQL config), `makemigrations --check --dry-run` no changes, fresh SQLite `migrate --no-input` (34 migrations OK), `runserver` + `GET /api/health/` 200 OK, `pytest` `385 passed, 1 skipped` in 6.87s. Not run locally: frontend `npm` suite (`node`/`npm` not installed on this Linux host; zero frontend files modified) and live GitHub Actions workflow run. |
| A2 | PARTIALLY_VERIFIED | 2026-12-24 | Fixed P0-2 failed-job reprocessing end to end: `DocumentViewSet.reprocess` atomically transitions eligible `FAILED` (or `force=True` non-`PROCESSING`) docs to `QUEUED`, clears `error_message`, resets `validation_status=PENDING`, logs operator `AuditLog(action="REPROCESS")`, and returns actual refreshed `doc.status`. `process_document_task` now atomically claims `[QUEUED, FAILED]` when `force=False` and guards `PARTIAL_SUCCESS`. Updated `frontend/src/hooks/useUploadQueue.ts` `retryItem` to route pipeline-failed (`force=false`) and validation-failed (`force=true`) backend docs cleanly and sync eager terminal responses. Verified: reproduced P0-2 before fix (`FAILED` stayed `FAILED` with no extraction); after fix `pytest tests/test_document_api.py -k reprocess` (`6 passed`, including real-task `test_reprocess_failed_document_executes_real_task_end_to_end` without mocking `.delay`), `pytest tests/test_celery_tasks.py -k "retry_failed or partial_success or idempotency or claim"` (`7 passed`), full backend suite `389 passed, 1 skipped` in 6.81s. Not run locally: frontend `npm test` / `build` / `lint` (`node`/`npm` not installed on this Linux host). |
| A3 | PARTIALLY_VERIFIED | 2026-12-24 | Fixed P0-3 broker-down enqueue failure: `DocumentViewSet.create` now commits the `Document` row inside `transaction.atomic()` before dispatching via `_enqueue_document_safely()`; on broker error in `create` or `reprocess`, the document is transitioned to retryable `FAILED` with `metadata["enqueue_failed"]=True`, zero orphan `QUEUED` rows remain, and API returns HTTP `503` with `document_id` + `retryable: true`. Subsequent successful enqueue clears `enqueue_failed`. Added safe broker-resilient `enqueue_reconciliation_task()` wrapper in `tasks.py`. Updated `frontend/src/hooks/useUploadQueue.ts` to capture `backendId` from `503` upload responses so Retry calls `/reprocess/` instead of re-uploading a duplicate. Verified: `pytest tests/test_document_api.py -k broker_down` (`2 passed`, including recovery via `/reprocess/`), `pytest tests/test_celery_tasks.py -k broker_failure` (`1 passed`), full backend suite `392 passed, 1 skipped` in 6.96s. Not run locally: frontend `npm` suite (`node`/`npm` not installed on this Linux host). |
| A4 | PARTIALLY_VERIFIED | 2026-12-24 | Neutralized P0-4 mock fabrication: added `DOCUMIND_ALLOW_MOCK_LLM` setting (`False` default) and `assert_mock_provider_allowed()` guard refusing mock when `DEBUG=False` unless explicitly opted in; removed canned `DEFAULT_MOCK_INVOICE_JSON` (`INV-MOCK-001`) from `tasks.py` so unconfigured mock returns `{}` (zero fabricated fields); tagged mock outputs with `metadata["is_mock"]=True`, `extraction_provider="mock"`, `extraction_mode="mock"`, added `MOCK_EXTRACTION_USED` warning, and prevented mock extractions from ever reaching `VERIFIED` (downgraded to `NEEDS_REVIEW`); exposed `is_mock` on `DocumentListSerializer` & `DocumentDetailSerializer` (plus `extraction_provider` on detail); fixed stale metadata refresh in `_enqueue_document_safely`; added prominent mock banner in `ReviewWorkspaceHeader.tsx`, `Mock` pill in `DashboardOverview.tsx`, and `isMockDocument()` helper + unit test. Verified: `pytest tests/test_llm_client.py -k mock_provider` (`3 passed`), `pytest tests/test_celery_tasks.py -k mock_provider` (`4 passed`), full backend suite `398 passed, 1 skipped` in 6.99s. Not run locally: frontend `npm` suite (`node`/`npm` not installed on this Linux host). |
| A5 | PARTIALLY_VERIFIED | 2026-12-24 | Added `.env.example` (all env vars documented), `backend/Dockerfile`, `frontend/Dockerfile`, `frontend/nginx.conf`, `.dockerignore` files, `docker-compose.yml` (`pgvector/pgvector:pg16`, `redis:7-alpine`, `backend`, `worker`, `frontend`), idempotent `manage.py seed_demo_user` command (refuses `DEBUG=False` without `--force`), `scripts/generate_samples.py` generating 6 synthetic samples in `data/samples/` (clean PDF, math-mismatch PDF, matching XLSX ledger, CSV, PNG receipt, 2-frame compressed TIFF), `docs/walkthrough-script.md`, complete runnable `README.md`, and `backend/tests/test_seed_demo_user.py`. Verified: all 6 samples generated and parsed/validated via `DocumentIngestionService`/Pillow; clean-DB local walkthrough (`manage.py check` -> `migrate` -> `seed_demo_user` -> `runserver` -> `/api/health/` 200 -> `/api/auth/login/` JWT -> `/api/documents/` 200 -> upload `invoice_acme_clean.pdf` 201); `pytest tests/test_seed_demo_user.py` (`3 passed`); full backend suite `401 passed, 1 skipped` in 7.91s. Not run locally: `docker compose config/up` (`docker` not installed on host) and frontend `npm` dev/test (`node`/`npm` not installed on host). |
| A6–B6 | PENDING | — | Waiting for user acceptance of A5 before starting A6. |
