# BYTE CITY | NIGHT WATCH

Real-time deterministic fraud rule engine and banking night monitoring service for **BYTE CITY | AI Hackathon (RUET CSE Fest 2K27)**, presented by Pubali Bank PLC.

---

## 1. Challenge Overview & Architecture

Every simulated banking night (`session_id`) streams events (`seq = 1..N`) to `POST /decide`. The service:
- Reconstructs event order per `session_id` (handling out-of-order waves up to `gap_timeout_ms`, duplicate replays, `PAYLOAD_MISMATCH`, and `STALE_SEQ`).
- Compiles Desk English fraud rules deterministically into executable ASTs (`SESSION_START` and `RULES_UPDATE`).
- Computes built-in facts and 34 historical `f.*` features over prior valid, non-duplicate events in `seq` order.
- Enforces the 7-step banking decision pipeline with `Decimal`-safe arithmetic, PostgreSQL row-level locking (`SELECT ... FOR UPDATE`), hold capacity per Dhaka hour, permanent freezes, and `ANALYST_VERDICT` resolution.
- Provides a non-graded **Organizer Testing UI** at `/tester`.

## 2. Technology Stack

- **Backend**: Python 3.11+, FastAPI, Pydantic, Uvicorn (`--workers 1` or multi-worker safe via PostgreSQL row locks)
- **Database**: PostgreSQL (Neon), SQLAlchemy 2.x (async), `asyncpg`, Alembic
- **Rule Engine**: Deterministic custom Lexer, Keyword Mapper, Parser, Compiler, Fact Resolver, and Evaluator (no external LLM runtime calls)
- **Testing UI**: HTML5, CSS3, Vanilla JavaScript (`/tester`)
- **QA**: Pytest, `pytest-asyncio`, HTTPX

## 3. Database Schema

Managed via Alembic (`alembic/versions/0001_initial_schema.py`):
- `sessions`: Per-night config, `next_expected_seq`, active ruleset metadata
- `accounts`: `(session_id, account_id)` unique, `Numeric(24,0)` `balance` & `reserved_balance`, `is_frozen`
- `events`: `(session_id, seq)` unique, indexed by `(session_id, ts)` and `(session_id, event_type)`, `JSONB` payload
- `event_responses`: `(session_id, seq)` unique, `payload_hash`, `canonical_payload`, `http_status`, `response_body` for exact duplicate replay
- `holds`: `(session_id, ref_seq)` unique, `dhaka_hour` for hourly capacity enforcement, `status` (`OPEN` / `FRAUD` / `LEGIT`)
- `confirmed_fraud_payees`: `(session_id, counterparty_account_id)` unique
- `rulesets` & `compiled_rules`: Versioned ruleset history and compiled ASTs

## 4. Environment & Neon PostgreSQL Setup

1. Copy `.env.example` to `.env` (already created locally with a placeholder).
2. Set `DATABASE_URL` in `.env` to your Neon PostgreSQL connection string:
   ```env
   DATABASE_URL=postgresql://USER:PASSWORD@HOST/DBNAME?sslmode=require
   APP_ENV=production
   LOG_LEVEL=INFO
   CORS_ORIGINS=https://your-domain.example
   ```
   `app/config.py` automatically converts `postgresql://` to `postgresql+asyncpg://` and maps `sslmode=require` to `asyncpg` SSL `connect_args`.

## 5. Local Installation & Running

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate  |  Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt

# Run database migrations
alembic upgrade head

# Start the server
python run.py
```

- Health endpoint: `http://localhost:8000/health`
- Decision endpoint: `http://localhost:8000/decide`
- Organizer Testing UI: `http://localhost:8000/tester`

## 6. Running Tests

Tests use an isolated in-memory SQLite async engine (`tests/conftest.py`) and **never** touch your production Neon database:

```bash
python -m pytest -v
```

To replay Night 0 (`sample_data/Night_Watch_Night_0.json`) specifically:

```bash
python -m pytest tests/e2e/test_night0.py -v
```

## 7. Official API Reference

- `GET /health` -> `200 {"status":"ok"}`
- `POST /decide` -> `200` JSON decision (`decision`, `reason_codes`, `matched_rules`, `actions`, plus `balance_after`, `facts`, `explanation` on money events) or `400`/`409`/`422` `{"error":"<CODE>"}`.

## 8. Deployment (Public HTTPS)

A `Dockerfile` and `Procfile` are included for PaaS deployment (e.g., Render, Railway, Fly.io, Cloud Run):
1. Set `DATABASE_URL`, `APP_ENV=production`, and `CORS_ORIGINS` in the platform's environment variables.
2. Run `alembic upgrade head` as a release/pre-deploy command.
3. Start with `uvicorn app.main:app --host 0.0.0.0 --port $PORT --workers 1`.

## 9. Security Notes

- Never commit `.env` or real database credentials to GitHub (`.env` is in `.gitignore`).
- All database queries use SQLAlchemy parameterized ORM statements.
- Internal stack traces are logged server-side and never returned in public API responses.
