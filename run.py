#!/usr/bin/env python3
import sys

import uvicorn


if __name__ == "__main__":
    port = 8000
    print()
    print("TradeGuard production API starting")
    print(f"Local API: http://127.0.0.1:{port}")
    print("For production, run behind Caddy/HTTPS via docker compose.")
    print()
    sys.stdout.flush()

    try:
        uvicorn.run("backend.main:app", host="127.0.0.1", port=port, reload=False, log_level="info")
    except KeyboardInterrupt:
        print("\nTradeGuard API stopped.\n")
        sys.exit(0)
