import asyncio
import os
import random
from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.middleware.cors import CORSMiddleware

from backend.config import BASE_DIR, ALLOWED_ASSETS, SIMULATION_SPEED_MS
from backend.broker import BrokerInterface
from backend.strategy import update_price_history, evaluate_signals
from backend.explainer import explain_decision
from backend.verifier import verify_trade_proposal
from backend import database

app = FastAPI(title="TradeGuard AI decision engine and dashboard API")

# Enable CORS for local development
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Initialize database on startup
database.init_db()
broker = BrokerInterface()

# Bot Active Global Flag
BOT_ACTIVE = True

# Start-up background task handler
strategy_task = None

async def strategy_ticker_loop():
    """
    Background loop that acts as the simulated live market ticker.
    Fires every SIMULATION_SPEED_MS milliseconds.
    """
    global BOT_ACTIVE
    
    # Warmup buffers by ticking once on startup
    for symbol in ALLOWED_ASSETS:
        price = broker.get_latest_price(symbol)
        update_price_history(symbol, price)
        
    while True:
        try:
            if BOT_ACTIVE:
                # To simulate a natural scanning flow, we tick each asset in order
                for symbol in ALLOWED_ASSETS:
                    if not BOT_ACTIVE:
                        break
                        
                    # 1. Fetch current price (triggers sandbox price-walk)
                    price = broker.get_latest_price(symbol)
                    
                    # 2. Append to history windows
                    history = update_price_history(symbol, price)
                    
                    # 3. Pull current portfolio stats & open positions
                    balances = broker.get_portfolio_balances()
                    positions = broker.get_open_positions()
                    
                    qty_held = 0.0
                    matching = [p for p in positions if p["symbol"] == symbol]
                    if matching:
                        qty_held = matching[0]["quantity"]
                        
                    # 4. Evaluate Technical Signals
                    action, amount_usd, confidence, tech_reason = evaluate_signals(symbol, history, qty_held)
                    
                    # 5. Process signals through the Safety Shield
                    if action in ["BUY", "SELL"]:
                        approved, rejection_reason, cert_hash = verify_trade_proposal(
                            symbol, action, amount_usd, balances, positions, is_sandbox=broker.is_sandbox()
                        )
                        
                        # Generate explanatory justification
                        explanation = explain_decision(symbol, action, price, confidence, tech_reason)
                        
                        # Save decision to history audit log
                        database.add_decision(
                            symbol=symbol,
                            action=action,
                            confidence=confidence,
                            reason=explanation,
                            approved=approved,
                            rejection_reason=rejection_reason if not approved else None,
                            certificate_hash=cert_hash if approved else None
                        )
                        
                        # If approved by shield, dispatch execution to Broker API
                        if approved:
                            broker.execute_order(symbol, action, amount_usd)
                            
                    elif action == "HOLD" and random.random() < 0.08:
                        # Log occasional hold scans to terminal logs for dynamic, engaging layout!
                        explanation = explain_decision(symbol, "HOLD", price, confidence, tech_reason)
                        database.add_decision(
                            symbol=symbol,
                            action="HOLD",
                            confidence=confidence,
                            reason=explanation,
                            approved=True
                        )
            
            # Sleep until next simulation interval
            await asyncio.sleep(SIMULATION_SPEED_MS / 1000.0)
            
        except Exception as e:
            # Prevent background loop from crashing permanently
            database.add_risk_event("SYSTEM_ERROR", f"Error in strategy ticker: {str(e)}", "WARNING")
            await asyncio.sleep(2.0)

@app.on_event("startup")
async def startup_event():
    global strategy_task
    # Launch strategy ticker as a background task in the running event loop
    strategy_task = asyncio.create_task(strategy_ticker_loop())

@app.on_event("shutdown")
async def shutdown_event():
    if strategy_task:
        strategy_task.cancel()

# --- API ENDPOINTS ---

@app.get("/api/portfolio")
def get_portfolio():
    balances = broker.get_portfolio_balances()
    return {
        "bot_active": BOT_ACTIVE,
        "cash": balances["cash"],
        "equity": balances["equity"],
        "net_worth": balances["net_worth"],
        "daily_pl": balances["daily_pl"],
        "total_pl": balances["total_pl"],
        "mode": "Sandbox Simulator" if broker.is_sandbox() else "Alpaca Live"
    }

@app.get("/api/positions")
def get_positions():
    return broker.get_open_positions()

@app.get("/api/history")
def get_history():
    return {
        "decisions": database.get_all_decisions(40),
        "trades": database.get_all_trades(40),
        "risk_events": database.get_all_risk_events(40)
    }

@app.get("/api/market")
def get_market(symbol: str = "AAPL"):
    from backend.strategy import PRICE_HISTORY_BUFFERS
    history = PRICE_HISTORY_BUFFERS.get(symbol, [])
    if not history:
        # Generate baseline
        broker.get_latest_price(symbol)
        history = PRICE_HISTORY_BUFFERS.get(symbol, [])
    return {
        "symbol": symbol,
        "prices": history,
        "current_price": history[-1] if history else 0.0
    }

@app.post("/api/controls/toggle")
def toggle_bot():
    global BOT_ACTIVE
    BOT_ACTIVE = not BOT_ACTIVE
    database.add_risk_event(
        "MANUAL_OVERRIDE",
        f"Trading Agent execution {'RESUMED' if BOT_ACTIVE else 'PAUSED'} by manual user override.",
        "INFO" if BOT_ACTIVE else "WARNING"
    )
    return {"success": True, "bot_active": BOT_ACTIVE}

@app.post("/api/controls/close-all")
def close_all_positions():
    positions = broker.get_open_positions()
    liquidated = []
    for pos in positions:
        symbol = pos["symbol"]
        broker.execute_order(symbol, "SELL", 0.0)
        liquidated.append(symbol)
        
    database.add_risk_event(
        "MANUAL_OVERRIDE",
        f"EMERGENCY SHUTDOWN: Manual Close All triggered. Liquidated open positions in: {', '.join(liquidated)}." if liquidated else "Emergency close-all triggered (no active positions).",
        "CRITICAL"
    )
    return {"success": True, "liquidated": liquidated}

@app.post("/api/controls/reset")
def reset_system():
    database.clear_database()
    # Reset in-memory buffers
    from backend.strategy import PRICE_HISTORY_BUFFERS
    PRICE_HISTORY_BUFFERS.clear()
    
    # Pre-warm
    for symbol in ALLOWED_ASSETS:
        price = broker.get_latest_price(symbol)
        update_price_history(symbol, price)
        
    database.add_risk_event("INFO", "Simulation parameters and SQLite records successfully reset.", "INFO")
    return {"success": True}

# --- STATIC CONTENT ROUTING ---
frontend_dir = os.path.join(BASE_DIR, "frontend")

@app.get("/")
def get_index():
    return FileResponse(os.path.join(frontend_dir, "index.html"))

@app.get("/styles.css")
def get_css():
    return FileResponse(os.path.join(frontend_dir, "styles.css"))

@app.get("/app.js")
def get_js():
    return FileResponse(os.path.join(frontend_dir, "app.js"))
