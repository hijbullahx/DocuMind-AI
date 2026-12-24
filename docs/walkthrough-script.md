# DocuMind-AI — Recorded Walkthrough Script (3–5 Minutes)

Use this step-by-step script when recording the assessment submission walkthrough video. All sample documents referenced below are synthetic and live in `data/samples/`.

---

## Pre-Recording Checklist (30 seconds before hitting Record)
1. Start the stack via Docker Compose (`docker compose up --build`) or locally (Django API + Celery worker + Vite dev server).
2. Ensure `.env` has a live `GEMINI_API_KEY` or `OPENAI_API_KEY` configured (never display `.env` or API keys on screen).
3. Seed the demo auditor account:
   ```bash
   python manage.py seed_demo_user
   ```
   *(Docker: `docker compose exec backend python manage.py seed_demo_user`)*
4. Open `http://localhost:3000` in a clean browser window.

---

## Walkthrough Flow

### Scene 1 — Authentication & Role-Based Access (0:00 – 0:40)
- Show the **Login** screen and note that all document endpoints require JWT authentication plus the `Compliance Auditors` permission (unauthenticated requests return `401`, non-auditors return `403`).
- Log in with the seeded local demo auditor account (`auditor` / `DemoAuditor2026!`).
- Briefly show the **Dashboard** connected to the live Django REST Framework API (`/api/health/` green).

### Scene 2 — Multi-Format Batch Upload & Async Queue (0:40 – 1:45)
- Navigate to **Batch Upload & Queue**.
- Drag and drop three synthetic sample files from `data/samples/`:
  1. `invoice_acme_clean.pdf` (clean digital PDF)
  2. `invoice_acme_ledger.xlsx` (matching Excel ledger)
  3. `invoice_math_mismatch.pdf` (intentional $50 arithmetic discrepancy)
- Point out client-side pre-flight checks, per-file upload progress, and live polling of Celery background stages (`QUEUED → PROCESSING → SUCCESS`).
- Mention that if a job fails (e.g., transient worker error), clicking **Retry** invokes `POST /api/documents/{id}/reprocess/` and re-executes cleanly.

### Scene 3 — Side-by-Side Review, Validation & Audited Correction (1:45 – 3:00)
- Open `invoice_math_mismatch.pdf` in the **Review Workbench**.
- Point out:
  - Structured invoice header fields + itemized line items extracted into validated JSON.
  - Evidence grounding badges citing verbatim quotes from the source text.
  - Deterministic **Validation Findings** catching `MATH_TAX_ADDITION` (`$500 + $50 ≠ $600`, difference `$50.00`) automatically.
- Click **Edit**, correct `total` from `600.00` to `550.00`, provide a correction reason (e.g., `"Verified against subtotal + 10% tax"`), and save.
- Show that validation immediately re-evaluates to `VERIFIED` and the **Audit History** logs an immutable `MANUAL_CORRECTION` entry with operator username, old/new values, and timestamp.

### Scene 4 — Cross-Document Reconciliation (PDF vs Excel) (3:00 – 3:50)
- Navigate to **Cross-Reconciliation**.
- Select `invoice_acme_clean.pdf` as Document A and `invoice_acme_ledger.xlsx` as Document B.
- Run reconciliation and highlight the field-by-field comparison matrix (invoice number, supplier, subtotal, tax, total, and line items all matching cleanly within tolerance).

### Scene 5 — Full-Text Search & Closing Summary (3:50 – 4:30)
- Navigate to **Search**.
- Search for `"Kubernetes"` or `"INV-2026-1001"` and apply a status/file-type filter.
- Show ranked results with XSS-safe highlighted snippets and matched-field labels, then click a result to jump back into Review.
- Wrap up with a quick mention of automated test coverage (`pytest` + Node frontend tests) and where evaluation metrics live (`docs/evaluation-report.md`).
