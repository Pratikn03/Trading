# TradeGuard Production Runbook

This deployment is for a personal operator app, not public SaaS.

## First Deploy

1. Copy `.env.production.example` to `.env.production`.
2. Set `APP_DOMAIN`, `POSTGRES_PASSWORD`, `ALLOWED_ORIGINS`, Alpaca paper keys, and Telegram values.
3. Keep `ALPACA_MODE=paper` and `LIVE_TRADING_ENABLED=false`.
4. Start the stack:
   ```bash
   docker compose up -d --build
   ```
5. Create the operator:
   ```bash
   docker compose run --rm web-api python -m backend.production.bootstrap create-operator
   ```
6. Add the printed TOTP secret or provisioning URI to an authenticator app.

## Paper-First Gate

Run paper mode for at least five full market sessions before live arming. Do not set `LIVE_TRADING_ENABLED=true` until:

- backend tests pass;
- frontend build passes;
- worker logs show no broker reconciliation failures;
- Telegram alerts work;
- all submitted paper orders reconcile with Alpaca.

## Live Arming

1. Add live Alpaca keys to `.env.production`.
2. Set `ALPACA_MODE=live` and `LIVE_TRADING_ENABLED=true`.
3. Restart the stack.
4. Log in, verify TOTP, type `ARM LIVE TRADING`, and arm live mode.
5. The bot remains paused after arming; resume manually only after checking account/risk state.

## Kill Switch

The worker stops submitting orders when `bot_state.status = killed`. Daily loss, max drawdown, broker errors, or manual kill can set this state. Resume is blocked while killed; inspect `risk_events` and reset state only after root cause is understood.
