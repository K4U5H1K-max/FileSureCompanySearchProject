# FileSure Company Search Project

**Live Demo:** [https://file-sure-company-search-project.vercel.app/](https://file-sure-company-search-project.vercel.app/)

**Status:** Backend verified locally (`28/28` pytest, `17/17` ranking eval, `MRR = 1.0`). Frontend deployed on **Vercel** (`frontend/`), backend configured for Docker deployment on **Render** (`render.yaml`).

Production-oriented company search engine backend for **filesure.in**, built for CAs, lawyers, and business owners to search and rank Indian companies by **current name**, **old name**, **misspelled/phonetic name**, or **company number (CIN)**.

## Chosen Architecture — Approach B

**Python 3.12 · FastAPI / Uvicorn · Embedded SQLite (`FTS5` + Trigram, read-only) · Multi-Signal Python Reranker**

We selected **Approach B** over an in-process Python hash-map index (Approach A), an external DB/search cluster (Approach C), and dense vector embeddings (Approach D) because it keeps memory usage low and disk-backed as data grows, avoids external database server ops for launch, hardens naturally as a read-only public registry index, and keeps a clean repository seam for future migration to PostgreSQL (`pg_trgm` + `tsvector`) or OpenSearch.

### Key Architectural Decisions (DP1–DP7)

- **DP1 — Core Engine:** Embedded SQLite (`FTS5` `unicode61` + `trigram`) for Stage 1 candidate generation, paired with a Python multi-signal reranker for Stage 2.
- **DP2 — Name Precedence:** Strict ordering **`name` → `old_name` → fuzzy name** (`1.000`/`0.990` exact/canonical current `name`, `0.955`/`0.945` exact/canonical `old_name`, then `norm_core` and fuzzy tiers).
- **DP3 — Duplicate-Name Ordering:** All matching duplicates are fetched and ordered **alphabetically by location (`state` A → Z)**, with `company_number` ascending as the final deterministic tie-breaker.
- **DP4 — Similarity Cutoffs (Balanced):** `>= 0.450` primary `results`, `0.350–0.449` `"Did you mean..."` `suggestions`, `< 0.350` suppressed.
- **DP5 — Very Long Inputs:** Accepted and word-boundary truncated to **`120` normalized characters**, preserving `original_query` and returning `query_state: "truncated"` with a visible warning banner.
- **DP6 — CIN Typo Policy:** Fuzzy/typo CIN matches are allowed **only against structurally valid 21-char CINs** (`^[UL]\d{5}[A-Z]{2}\d{4}[A-Z]{3}\d{6}$`), preserve `original_query`, strictly prefer exact matches, carry a warning badge, and **never** mark fuzzy/partial CINs as verified identity (`is_verified_identity: false`).
- **DP7 — Filters & Safe Updates:** `status` and `state` filters included in v1 (default: all statuses/states so historical lookups work). Database updates are built offline into **versioned immutable artifacts** (`companies-<YYYYMMDD>-<sha256_short>.db` + `manifest.json`), never overwriting an open `mode=ro&immutable=1` file.

### Stage 1 — Multi-Channel Candidate Retrieval (No Global `LIMIT 200`)

To avoid evicting relevant companies before reranking, Stage 1 queries 6 isolated channels and merges/deduplicates by `company_number`:

1. **Exact CIN lookup** (unbounded)
2. **Exact current company-name lookup** (`norm_name` & `norm_core_name`, unbounded so all duplicates are fetched)
3. **Exact former-name (`old_name`) lookup** (`norm_old_name` & `norm_core_old_name`, unbounded)
4. **`FTS5` token-based retrieval** (`unicode61`, per-channel cap on large corpora)
5. **Trigram-based fuzzy retrieval** (`FTS5` `trigram` + short-token fallback, per-channel cap on large corpora)
6. **CIN prefix & segment-based retrieval** (`norm_cin` range, `cin_reg_no`, `cin_nic`, `cin_state_year`, `cin_year_type`)

### Deterministic Sorting

Every result and suggestion list uses one canonical sort key:

```python
(-round(similarity_score, 4), matched_field_rank, state_normalized_asc, company_number_asc)
```

where `matched_field_rank` is `0` (`company_number`), `1` (`name`), `2` (`old_name`).

### Security & Compatibility

- SQLite `FTS5` `trigram` tokenizer compatibility (`SQLite >= 3.34.0`, `ENABLE_FTS5`, temp-table probe) is verified at **both** index build time and API startup.
- Runtime opens the versioned `.db` strictly **read-only** (`mode=ro&immutable=1`, `0444`), uses **100% parameterized SQL**, escapes/quotes all `FTS5 MATCH` tokens, and enforces a query timeout.

## Backend Structure (`backend/`)

```text
backend/
├── app/
│   ├── __init__.py
│   ├── config.py          # Thresholds, limits, paths, CIN regex, status/state mappings
│   ├── normalization.py   # Normalizers, CIN parser/validator, phonetic skeleton, UX formatters
│   ├── db_schema.py       # SQLite schema DDL, FTS5 trigram probe, read-only URI helper
│   ├── models.py          # Immutable domain dataclasses & canonical sort_key
│   ├── classifier.py      # Query classification, OCR normalization, DP5 truncation
│   ├── repository.py      # CompanySearchRepository port & 6-channel read-only SQLite impl
│   ├── ranking.py         # Stage 2 multi-signal reranker & monotonic tier scoring
│   ├── schemas.py         # Pydantic v2 API response contracts
│   ├── service.py         # Search orchestration, filters, and UX guidance payloads
│   ├── middleware.py      # Security headers, structured JSON logging, rate limiter
│   └── main.py            # FastAPI app factory & endpoints
├── scripts/
│   ├── __init__.py
│   ├── build_index.py     # Offline builder: data/companies.csv -> versioned .db + manifest.json
│   ├── manual_search_cli.py # Read-only manual CLI tester (top 5 pretty print)
│   └── eval_ranking.py    # Offline golden ranking & latency evaluation suite
├── tests/
│   ├── __init__.py
│   ├── test_normalization.py
│   ├── test_build_index.py
│   ├── test_repository_and_ranking.py
│   ├── test_api.py
│   └── test_security_and_eval.py
├── ci/
│   └── backend-ci.yml     # Reference GitHub Actions workflow (copy to .github/workflows/)
├── artifacts/             # Generated immutable .db artifacts + manifest.json (gitignored)
├── Dockerfile             # Multi-stage non-root read-only production container
├── .dockerignore
├── .gitignore
└── requirements.txt
```

## Implementation Roadmap (Step by Step)

- [x] **Architecture & Decisions:** Approach B finalized with DP1–DP7 and 4 technical corrections.
- [x] **Step 1 — Core Modules & Offline Versioned Index Builder:** Normalization, `FTS5` `trigram` probe, SQLite schema, `build_index.py`, `manifest.json`, and tests.
- [x] **Step 2 — 6-Channel Read-Only Repository & Stage 2 Reranker:** Candidate retrieval, deduplication, monotonic scoring, DP2/DP3/DP6 rules, deterministic sorting.
- [x] **Step 3 — FastAPI Service & Edge-Case Contracts:** `/api/v1/companies/search`, `/api/v1/companies/filters`, `/health`, `/ready`, DP5 truncation, UX guidance payloads.
- [x] **Step 4 — Verification & Security Hardening:** Golden ranking eval suite (`17/17`, `MRR=1.0`), FTS5/SQL injection tests, rate limiting, security headers, structured JSON logging.
- [x] **Step 5 — Container & CI Atomic Artifact Switch:** Multi-stage non-root `Dockerfile`, CI rebuild + versioned `manifest.json` workflow template.
- [x] **Backend Verification:** `compileall`, module imports, dependencies, paths, active `.db` artifact, and direct `backend/scripts/` execution verified.

> **Deployment:** Frontend is live on Vercel at [https://file-sure-company-search-project.vercel.app/](https://file-sure-company-search-project.vercel.app/). Backend runs as a read-only Docker container on Render (`render.yaml` + `backend/Dockerfile`) with the versioned SQLite index baked into `/app/artifacts` at build time.
>
> **Required Environment Variables:**
> - **Vercel (`frontend/`):** `VITE_API_BASE_URL` — your Render backend URL (no trailing slash).
> - **Render:** `FILESURE_CORS_ORIGINS` — `https://file-sure-company-search-project.vercel.app` (no trailing slash).

> **Deferred / Optional Follow-Ups:** Pure-Python fuzzy reranker latency optimization (short-circuiting broad channels on exact CIN hits / precomputing trigrams).

## Quick Start Commands

From the repository root:

```powershell
# 1. Build a versioned immutable SQLite index artifact from data/companies.csv
python -m backend.scripts.build_index

# 2. Manual read-only CLI tester (also runnable directly inside backend/scripts)
python -m backend.scripts.manual_search_cli --query "Everline Foods Pvt Ltd"

# 3. Run the FastAPI backend locally
uvicorn backend.app.main:app --reload

# 4. Run tests & golden ranking evaluation
python -m pytest backend/tests -v
python -m backend.scripts.eval_ranking

# 5. Build & run the production container
docker build -f backend/Dockerfile -t filesure-search-backend:latest .
docker run --rm -p 8000:8000 filesure-search-backend:latest
```
