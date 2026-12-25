# Sanket AI (संकेत AI)

> **Enterprise design-inspection / brand-governance platform.**
> Catch off-brand creatives before they publish — not after the damage is done.

Marketing teams ship hundreds of assets a month, and brand violations slip
through: colour drift from the approved palette, exaggerated claims
("guaranteed 100% uptime"), WCAG contrast failures, banned terminology.
LLMs alone hallucinate exact HEX values and miscalculate contrast, so Sanket
AI measures what can be measured deterministically first, then uses AI for
semantic reasoning, then routes the result through a human approval workflow.

## How inspection works

```text
Uploaded creative (image / PDF / text)
  │
  ├─ Stage 1 — Deterministic measurement (no LLM)
  │    • OpenCV/Pillow: Canny edge density, Laplacian clutter/complexity,
  │      whitespace ratio, palette extraction
  │    • CIELAB ΔE colour difference vs. approved brand palette
  │    • WCAG 2.1 relative-luminance contrast ratio (AA 4.5:1, AAA 7:1)
  │    • OCR text extraction wired into the pipeline (Tesseract if its binary
      is installed, otherwise bundled RapidOCR/ONNX fallback)
  │    • Regex boundary matching for prohibited terms
  │
  ├─ Stage 2 — AI semantic reasoning (real AI; requires API keys)
  │    • Google Gemini (vision + text) and Groq, behind a provider gateway
  │      with fallback; output validated against Pydantic schemas
  │    • Claim verification: Verified / Unsupported / Contradictory /
  │      Potentially Outdated / Requires Human Verification
  │    • Brand knowledge-base retrieval (see "Data & retrieval" — read the
  │      honest note there before quoting "pgvector")
  │
  └─ Stage 3 — Remediation & governance
       • Auto-fix suggestions (palette remapping, contrast boost)
       • Role-based approval workflow with escalation for high-risk claims
       • Append-only JSONL audit log per organisation
```

**AI features are AI-only.** Brand DNA synthesis, visual/poster analysis and
semantic reasoning run on real models and require `GEMINI_API_KEY` (primary)
and/or `GROQ_API_KEY` in the environment — see `.env.example`. There is no
local/rule-based substitute and nothing is labelled AI-generated unless a
real model produced it: without a key, Brand DNA generation returns HTTP 503
and AI inspection reports itself unconfigured. The deterministic stage above
is measurement (colour/contrast/OCR maths), not AI, and still runs without
keys.

Live-verified 2026-12-25 against the Gemini API with
`gemini-3.1-flash-lite`: Brand DNA synthesis from company facts (all 13
sections, validated against the Pydantic schema) and visual poster analysis
(correctly flagged a prohibited "Guaranteed 100% results" claim; alignment
65/100, confidence 0.95). Groq paths are implemented but were not
live-tested (no Groq key available).

## Features

- **Brand DNA & knowledge base** — per-organisation brand profiles, guideline
  ingestion with versioning, and retrieval over approved brand knowledge.
- **Content review** — upload a creative or paste copy; get scored issues with
  explanations and recommended corrections.
- **Claim verification** — superlatives, guarantees, awards, and percentages
  classified into five states with evidence requirements.
- **Accessibility checker** — WCAG contrast, readability, alt-text checks.
- **Brand co-pilot** — Q&A and copy rewriting grounded in the brand profile.
- **Approval workflow** — submit → review → approve/reject/escalate, with
  comments, versioning, and high-risk claims restricted to authorised
  reviewers/administrators.
- **Multi-tenancy & RBAC** — organisations (`org_id`) partition brands,
  knowledge, reviews, storage, and audit logs; roles gate approvals and
  admin actions.
- **Audit logs** — per-org JSONL event trail with a SHA-256 hash chain
  (`verify_chain()` detects tampering); viewable at frontend `/audit`,
  approvals at `/approvals`.
- **Backup/restore CLI** — `scripts/backup_restore.py` (backup, verify,
  restore, list, recreate-demo).

## Tech stack

| Layer | Technology |
| :--- | :--- |
| Backend | Python 3.11+, FastAPI, Pydantic v2 (`backend/app/`) |
| Deterministic CV/OCR | OpenCV (headless), Pillow, NumPy, ColorThief, PyMuPDF, Tesseract OCR via pytesseract with RapidOCR (ONNX) fallback |
| AI providers | Google Gemini (primary, live-verified), Groq (implemented, not live-tested); real AI only, key required |
| Frontend | Next.js 15 + React 19 + TypeScript + Tailwind CSS 3 (`frontend/`, routes `/`, `/company`, `/check`, `/approvals`, `/audit`), plus the legacy static dashboard served by FastAPI (`backend/app/static/`) |
| Data | Local JSON stores under `data/db/` by default; optional Supabase PostgreSQL (schema + RLS + pgvector in `backend/supabase_schema.sql`) |
| Tests | Pytest (`tests/`, 219 tests) |
| Deploy | Render blueprint (`render.yaml`, two web services) |

### Data & retrieval — honest note

Out of the box there is **no database server**: state lives in JSON files
under `data/db/` and uploads under `data/storage/`. Knowledge-base retrieval
computes cosine similarity in Python over 384-dimensional vectors produced by
a deterministic token/bigram hashing scheme
(`backend/app/services/knowledge_service.py`) — that is lexical hashing, not
a learned semantic embedding model. `backend/supabase_schema.sql` provides
the PostgreSQL/pgvector version of the schema (vector column, RLS policies,
cosine search function) for when Supabase is configured; the running app
only uses it if you set the `SUPABASE_*` variables and apply that SQL.

## Quickstart

Prerequisites: Python 3.11+ and Node 20+ (frontend only). OCR works out of
the box via the bundled RapidOCR (ONNX) fallback; installing the Tesseract
binary (`apt install tesseract-ocr` / `brew install tesseract`) is optional
and preferred when present (faster, better on stylised posters).

```bash
git clone https://github.com/sureshsavant576-create/dark-lord.git
cd dark-lord

python -m venv venv
source venv/bin/activate        # Linux/macOS
# .\venv\Scripts\activate       # Windows

pip install -r requirements.txt
cp .env.example .env            # set GEMINI_API_KEY for real AI features
```

Run the backend (serves the API and the static dashboard):

```bash
python -m uvicorn backend.app.main:app --host 0.0.0.0 --port 8000
```

| URL | What |
| :--- | :--- |
| `http://localhost:8000/` | Static dashboard (also `/company`, `/check` and aliases) |
| `http://localhost:8000/docs` | OpenAPI docs |
| `http://localhost:8000/api/v1/health` | Health check |

Optionally run the Next.js frontend (proxies `/api/v1` to the backend):

```bash
cd frontend
npm ci
npm run dev                     # http://localhost:3000
```

Note: `BACKEND_INTERNAL_URL` (see `frontend/.env.example`) is baked into the
Next.js rewrites at **build** time, so set it before `npm run build` if the
backend is not on `http://127.0.0.1:8000`.

### Configuration

All variables are documented in [`.env.example`](.env.example), which mirrors
`backend/app/core/config.py`. The important ones: `GEMINI_API_KEY`,
`GROQ_API_KEY`, `SUPABASE_URL` / `SUPABASE_ANON_KEY` /
`SUPABASE_SERVICE_ROLE_KEY`, and `JWT_SECRET_KEY` (required in production —
without it a local secret file is generated and sessions die on restart).
Never commit a real `.env`; never put server secrets in `NEXT_PUBLIC_*`.

### Demo account

Outside production, the backend seeds a local demo administrator
(`demo@sanket.ai`) so the dashboard can be explored immediately. With
`ENVIRONMENT=production` demo seeding, demo login, and `X-User-*` header
identity are **disabled by default** (override only via `ENABLE_DEMO_USER` /
`ALLOW_HEADER_AUTH` — never on a public deployment). No demo credential is
hardcoded in the frontend. (The password is deliberately not printed here.)

## Tests

```bash
python -m pytest tests/ -v
```

219 tests across 30 files (unit + API + security/workflow suites).
CI (`.github/workflows/ci.yml`) runs the suite with Tesseract installed and
builds the frontend. Note: a green run depends on the current state of
`backend/` and `frontend/`; check CI rather than trusting a number in this
README.

## Repository layout

```text
backend/app/
  main.py            FastAPI app, middleware, static dashboard
  api/               Routers: auth, orgs, brands, inspections, knowledge,
                     reviews, claims, accessibility, workflow, insights,
                     audit, storage, system
  core/              Config, auth/RBAC, security, org service, backup
  services/          Inspection, OCR, OpenCV analysis, accessibility,
                     claims, workflow, audit, co-pilot, remediation, …
  preprocessing/     Colour extraction (CIELAB ΔE), image/document parsing
  ai/                Provider gateway (Gemini / Groq / …)
  static/            Legacy dashboard (HTML/CSS/JS)
backend/supabase_schema.sql   Optional PostgreSQL/pgvector/RLS schema
frontend/            Next.js 15 app (src/app, src/components, src/lib/api.ts)
tests/               Pytest suite
scripts/             backup_restore.py CLI; demo seed + manual smoke check
data/                Runtime state (git-ignored except .gitkeep files)
render.yaml          Render deployment blueprint
```

## Deployment notes (Render)

`render.yaml` defines backend + frontend services. Before deploying publicly:

1. Set `JWT_SECRET_KEY` and the provider/Supabase secrets in the dashboard
   (`sync: false` entries).
2. **Ephemeral disk:** without Supabase (or a persistent disk), `data/` is
   wiped on restart/redeploy — users, reviews, uploads, audit logs.
3. **No Tesseract** on Render's native Python runtime: OCR uses the bundled
   RapidOCR fallback (works, ~3s/image). Use Docker + Tesseract if faster or
   higher-accuracy production OCR is required.
4. **Demo account** is disabled automatically when `ENVIRONMENT=production`
   (set in `render.yaml`); do not re-enable it publicly.
5. Verify the configured Gemini/Groq model IDs exist on your accounts;
   provider catalogs change and `.env.example`/`render.yaml`/`config.py`
   defaults must stay in sync.

## Known limitations

- Multi-page PDFs: only the first page is visually inspected.
- Static images/social ads are the target; no video frame analysis.
- Default storage is single-node JSON files — fine for demo/small teams,
  not a substitute for the PostgreSQL deployment.
- Retrieval vectors are deterministic lexical hashes (see honest note above),
  so "semantic" search quality is limited until a real embedding model and
  pgvector are wired in.

## License

Proprietary — all rights reserved. See [LICENSE](LICENSE).
© 2026 Sanket AI.
