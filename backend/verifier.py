import datetime
import hashlib
from typing import Tuple, Dict
from backend.config import (
    ALLOWED_ASSETS, MAX_SINGLE_TRADE, MAX_POSITION_SIZE,
    MAX_DAILY_LOSS, MAX_DRAWDOWN, MAX_DAILY_TRADES,
    MIN_CASH_RESERVE, STARTING_CAPITAL
)
from backend import database

def get_est_time() -> datetime.datetime:
    """
    Get current Eastern Time (EST/EDT) using UTC baseline offsets.
    """
    utc_now = datetime.datetime.now(datetime.timezone.utc)
    # Average GMT-5 offset for Eastern Time
    return utc_now - datetime.timedelta(hours=5)

def is_market_hours(force_open_in_sandbox: bool = True) -> Tuple[bool, str]:
    """
    Checks if current time is within US Market Session hours (9:30 AM - 4:00 PM EST, Mon-Fri).
    If in sandbox mode and force_open_in_sandbox is True, it returns (True, "SANDBOX_MOCK_OPEN").
    """
    if force_open_in_sandbox:
        return True, "Enforced Open (Sandbox Mode Active)"
        
    est = get_est_time()
    weekday = est.weekday()
    
    if weekday >= 5:
        return False, f"Weekend closed (Current EST: {est.strftime('%A %H:%M')})"
        
    time_est = est.time()
    market_open = datetime.time(9, 30)
    market_close = datetime.time(16, 0)
    
    if time_est < market_open or time_est > market_close:
        return False, f"Outside market hours (Current EST: {est.strftime('%H:%M:%S')}, open 9:30-16:00)"
        
    return True, "Within Active Market Session"

def is_outside_cooloff_zones(force_open_in_sandbox: bool = True) -> Tuple[bool, str]:
    """
    Enforces the first 10 minutes (9:30 - 9:40 AM) and last 10 minutes (3:50 - 4:00 PM) cool-off buffers.
    """
    if force_open_in_sandbox:
        return True, "Enforced Active (Sandbox Mode Active)"
        
    est = get_est_time()
    time_est = est.time()
    
    cooloff_start_end = datetime.time(9, 40)
    cooloff_end_start = datetime.time(15, 50)
    
    if time_est >= datetime.time(9, 30) and time_est < cooloff_start_end:
        return False, "Market Open Opening Volatility Cool-Off (9:30 - 9:40 AM)"
        
    if time_est > cooloff_end_start and time_est <= datetime.time(16, 0):
        return False, "Market Close Liquidations Volatility Cool-Off (3:50 - 4:00 PM)"
        
    return True, "Clear of Session Volatility Zones"

def generate_safety_certificate(symbol: str, action: str, amount: float, timestamp: str) -> str:
    """
    Generates a unique cryptographic audit certificate hash for an approved trade.
    """
    secret_salt = "TradeGuardSafetyShieldV1.0"
    payload = f"{symbol}-{action}-{amount}-{timestamp}-{secret_salt}"
    return hashlib.sha256(payload.encode()).hexdigest()[:16].upper()

def verify_trade_proposal(symbol: str, action: str, amount_usd: float, balances: dict, open_positions: list, is_sandbox: bool = True) -> Tuple[bool, str, str]:
    """
    TradeGuard Verification Safety Shield. Runs the 9 core retail rules.
    Returns: (approved: bool, rejection_reason: str, certificate_hash: str)
    """
    timestamp_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    
    # 1. Allowed Asset Check
    if symbol not in ALLOWED_ASSETS:
        reason = f"Asset {symbol} is forbidden. Allowed: {', '.join(ALLOWED_ASSETS)}"
        database.add_risk_event("SAFETY_VIOLATION", f"Blocked proposal for forbidden asset: {symbol}", "WARNING")
        return False, reason, ""
        
    # If the action is HOLD, it passes risk checks automatically as no capital is deployed
    if action == "HOLD":
        return True, "", ""
        
    # 2. Single Trade Size Limit (Max $25)
    if action == "BUY" and amount_usd > MAX_SINGLE_TRADE:
        reason = f"Proposed trade size ${amount_usd:.2f} exceeds strict limit of ${MAX_SINGLE_TRADE:.2f}"
        database.add_risk_event("SAFETY_VIOLATION", f"Blocked trade: size ${amount_usd:.2f} too large for {symbol}", "WARNING")
        return False, reason, ""
        
    # 3. Max Position Limit (Max $40 total in single asset)
    if action == "BUY":
        existing_val = 0.0
        matching = [p for p in open_positions if p["symbol"] == symbol]
        if matching:
            existing_val = matching[0]["market_value"]
            
        if existing_val + amount_usd > MAX_POSITION_SIZE:
            reason = f"Combined position value ${existing_val + amount_usd:.2f} violates limit of ${MAX_POSITION_SIZE:.2f} on {symbol}"
            database.add_risk_event("SAFETY_VIOLATION", f"Blocked trade: position limit breach on {symbol} (holds ${existing_val:.2f})", "WARNING")
            return False, reason, ""
            
    # 4. Daily Loss Check (Max $10 daily drawdown)
    daily_pl = balances["daily_pl"]
    if daily_pl <= -MAX_DAILY_LOSS:
        reason = f"Daily cumulative loss ${daily_pl:.2f} exceeds allowance of -${MAX_DAILY_LOSS:.2f}. Auto-Shutdown active."
        database.add_risk_event("SHUTDOWN", f"Trading disabled: daily loss trigger hit (${daily_pl:.2f})", "CRITICAL")
        return False, reason, ""
        
    # 5. Drawdown Threshold Check (Max $30 total drawdown, net worth < $370)
    net_worth = balances["net_worth"]
    total_drawdown = STARTING_CAPITAL - net_worth
    if total_drawdown >= MAX_DRAWDOWN:
        reason = f"Portfolio net worth ${net_worth:.2f} hit maximum drawdown buffer. Trade blocked."
        database.add_risk_event("SHUTDOWN", f"Drawdown trigger: Portfolio value ${net_worth:.2f} < ${STARTING_CAPITAL - MAX_DRAWDOWN:.2f}", "CRITICAL")
        return False, reason, ""
        
    # 6. Max Daily Trades Check (Max 3/day)
    # Count filled trades in database for today
    today_str = datetime.date.today().isoformat()
    conn = database.get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT COUNT(*) FROM trades WHERE date(timestamp) = ? AND status = 'FILLED'", (today_str,))
    today_trades = cursor.fetchone()[0]
    conn.close()
    
    if today_trades >= MAX_DAILY_TRADES:
        reason = f"Daily trade executions count ({today_trades}) has reached its limit of {MAX_DAILY_TRADES} trades."
        database.add_risk_event("SAFETY_VIOLATION", "Blocked trade: daily executions capacity exhausted", "WARNING")
        return False, reason, ""
        
    # 7. Minimum Cash Reserve (Must preserve at least $100 cash)
    if action == "BUY":
        cash = balances["cash"]
        if cash - amount_usd < MIN_CASH_RESERVE:
            reason = f"Order reduces cash to ${cash - amount_usd:.2f}, breaching minimum reserve of ${MIN_CASH_RESERVE:.2f}"
            database.add_risk_event("SAFETY_VIOLATION", f"Blocked purchase: cash reserve threshold reached (Cash: ${cash:.2f})", "WARNING")
            return False, reason, ""
            
    # 8. Market Hours Session Check (9:30 AM - 4:00 PM EST)
    hours_ok, hours_msg = is_market_hours(force_open_in_sandbox=is_sandbox)
    if not hours_ok:
        database.add_risk_event("SAFETY_VIOLATION", f"Blocked proposal: market closed ({hours_msg})", "INFO")
        return False, hours_msg, ""
        
    # 9. Opening & Closing Cool-off zone check
    cooloff_ok, cooloff_msg = is_outside_cooloff_zones(force_open_in_sandbox=is_sandbox)
    if not cooloff_ok:
        database.add_risk_event("SAFETY_VIOLATION", f"Blocked proposal: volatility buffer zone ({cooloff_msg})", "INFO")
        return False, cooloff_msg, ""
        
    # --- Passed All Safety Rules! Issue Crypto Certificate ---
    cert_hash = generate_safety_certificate(symbol, action, amount_usd, timestamp_str)
    database.add_risk_event("INFO", f"Safety certificate issued: {cert_hash} for {action} {symbol}", "INFO")
    
    return True, "", cert_hash
