# TradeGuard Production

TradeGuard is a personal, paper-first trading control app for Alpaca. It has a FastAPI backend, a separate trading worker, Postgres persistence, a light React dashboard, TOTP-protected operator access, Telegram alerts, and portfolio-percent risk controls.

This is not public SaaS. Treat it as a private trading system and keep it behind HTTPS with one trusted operator account.

## Architecture

- `web-api`: FastAPI app for auth, dashboard APIs, audit logging, and control commands.
- `trading-worker`: independent process that owns broker reconciliation, strategy evaluation, verifier checks, order submission, and durable kill-switch behavior.
- `postgres`: production database for users, sessions, bot state, commands, risk profiles, audit events, snapshots, decisions, and orders.
- `caddy`: HTTPS reverse proxy and static frontend server.
- `frontend`: Vite React TypeScript dashboard with a light UI and bundled charting.

## Production Runbook

See [docs/production-runbook.md](docs/production-runbook.md).

Short version:

```bash
cp .env.production.example .env.production
# edit .env.production
docker compose up -d --build
docker compose run --rm web-api python -m backend.production.bootstrap create-operator
```

Keep `ALPACA_MODE=paper` and `LIVE_TRADING_ENABLED=false` until the paper-first gate in the runbook has passed.

## Local Development

Backend:

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python run.py
```

Frontend:

```bash
cd frontend
npm install
npm run dev
```

## Verification

Backend tests:

```bash
venv/bin/python -m unittest discover -s backend -p 'test_*.py'
```

Frontend build and smoke test:

```bash
cd frontend
npm run build
npm run test:e2e
```

Deployment config:

```bash
APP_DOMAIN=tradeguard.example.com POSTGRES_PASSWORD=not-a-real-password docker compose config
DATABASE_URL=sqlite:///:memory: venv/bin/alembic upgrade head
```
