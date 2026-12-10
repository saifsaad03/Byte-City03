# BYTE CITY | NIGHT WATCH

Real-time deterministic fraud rule engine and banking night monitoring service for **BYTE CITY | AI Hackathon (RUET CSE Fest 2K27)**, presented by Pubali Bank PLC.

## 1. Architecture (Zero-Latency In-Memory)

- **API**: FastAPI + Uvicorn (`--workers 1`) exposing `GET /health` and `POST /decide` (plus non-graded Organizer Testing Console at `/tester`).
- **State Store**: Isolated per-`session_id` in-memory store (`app/services/session_store.py`) with `asyncio.Lock` and `asyncio.Condition` for out-of-order (`gap_timeout_ms`) buffering and concurrency safety. No external database required.
- **Rule Engine**: Deterministic Desk English parser, compiler, fact resolver (8 built-in facts + 49 `f.*` features), and evaluator (`DECLINE > HOLD > APPROVE`, winning-decision `reason_codes`, `422 COMPILATION_FAILED`).
- **Banking Engine**: `Decimal`-safe balances, open holds, Dhaka-hour hold capacity, permanent freezes, `INTERNAL` transfers, and `ANALYST_VERDICT` resolution.

## 2. Local Run

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate  |  Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
python run.py
```

- Health: `http://localhost:8000/health`
- Decide: `POST http://localhost:8000/decide`
- Testing Console: `http://localhost:8000/tester`

## 3. Running Tests

```bash
python -m pytest -v
```

## 4. Public HTTPS Deployment (Render / Railway / Fly.io)

Deploy directly from GitHub (`--workers 1` is required for in-memory session state):

- **Build Command**: `pip install -r requirements.txt`
- **Start Command**: `uvicorn app.main:app --host 0.0.0.0 --port $PORT --workers 1`
- **Health Check Path**: `/health`
- **Environment Variables**: `APP_ENV=production`, `LOG_LEVEL=INFO` (no `DATABASE_URL` needed)
