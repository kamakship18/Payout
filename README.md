# Payout Engine

A backend for merchant payouts: **ledger-based balances in paise**, **row-level locking**, **idempotent creates**, and **Celery** processing with a **stale-processing sweep** and retries.

**Design doc:** [docs/PAYOUT_ENGINE_MASTER_PLAN.md](docs/PAYOUT_ENGINE_MASTER_PLAN.md)

## What you need locally

| Service | Role |
|--------|------|
| **PostgreSQL** | Application data |
| **Redis** | Celery broker and result backend |

No external bank or payment API is required. Payouts are simulated with `BANK_SIMULATION_SUCCESS` (see below).

## Quick start

### 1. Environment

```bash
cp .env.example .env
# Edit .env if your Postgres/Redis differ from defaults.
```

If `python-dotenv` is installed (included in `requirements.txt`), Django loads `.env` automatically.

### 2. Backend

```bash
python -m venv venv
source venv/bin/activate   # Windows: venv\Scripts\activate
pip install -r requirements.txt

# Create DB (adjust user/host as needed), e.g.:
createdb payout

python manage.py migrate
python manage.py createsuperuser   # optional — enables Django admin at /admin/

# Seed a merchant + balance (or use: python seed.py if present)
python manage.py shell
```

```python
from apps.payouts.models import Merchant, LedgerEntry
m = Merchant.objects.create(name="Demo Merchant")
LedgerEntry.objects.create(
    merchant=m,
    amount_paise=1_000_000,
    entry_type=LedgerEntry.EntryType.CREDIT,
    reference_type="topup",
)
print("merchant id:", m.id)
```

```bash
# Terminal 1 — Redis
docker run --rm -p 6379:6379 redis

# Terminal 2 — Django
python manage.py runserver

# Terminal 3 — Celery worker (optional BANK_SIMULATION_SUCCESS=true for deterministic outcomes)
export BANK_SIMULATION_SUCCESS=true
celery -A config worker -l info

# Terminal 4 — Celery beat (stale processing sweep every 15s)
celery -A config beat -l info
```

### 3. Frontend

```bash
cp frontend/.env.example frontend/.env.local   # optional
cd frontend && npm install && npm run dev
```

The frontend runs on `http://localhost:5173`. Make sure the merchant ID input matches the ID you created in the shell.

```bash
chmod +x scripts/start-dev-stack.sh scripts/stop-dev-stack.sh   # once
./scripts/start-dev-stack.sh    # writes logs to .logs/, stops with ./scripts/stop-dev-stack.sh
```

Ensure **Redis** and **PostgreSQL** are running first (`brew services` or Docker).

## Tests

```bash
python manage.py test apps.payouts.tests
```

Includes concurrency and idempotency coverage.

## Project layout (high level)

```
config/           # Django settings, Celery, URLs
apps/payouts/     # Models, services, API, tasks, tests
frontend/         # Vite + React + Tailwind
docs/             # Architecture and phased prompts
```
