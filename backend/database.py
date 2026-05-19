import sqlite3
import os
from datetime import datetime
from backend.config import DB_PATH, STARTING_CAPITAL

def get_db_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # 1. Create trades table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS trades (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        symbol TEXT NOT NULL,
        action TEXT NOT NULL, -- BUY or SELL
        quantity REAL NOT NULL,
        price REAL NOT NULL,
        fee REAL NOT NULL,
        status TEXT NOT NULL, -- PENDING, FILLED, FAILED
        timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
    )
    """)
    
    # 2. Create agent_decisions table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS agent_decisions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        symbol TEXT NOT NULL,
        action TEXT NOT NULL, -- BUY, SELL, HOLD
        confidence REAL NOT NULL,
        reason TEXT NOT NULL,
        approved INTEGER NOT NULL, -- 0 or 1
        rejection_reason TEXT,
        certificate_hash TEXT,
        timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
    )
    """)
    
    # 3. Create portfolio_snapshots table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS portfolio_snapshots (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        cash REAL NOT NULL,
        equity REAL NOT NULL,
        daily_pl REAL NOT NULL,
        total_pl REAL NOT NULL,
        timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
    )
    """)
    
    # 4. Create risk_events table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS risk_events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        event_type TEXT NOT NULL, -- SAFETY_VIOLATION, MANUAL_OVERRIDE, SHUTDOWN
        message TEXT NOT NULL,
        severity TEXT NOT NULL, -- INFO, WARNING, CRITICAL
        timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
    )
    """)
    
    # 5. Insert initial portfolio snapshot if database is brand new
    cursor.execute("SELECT COUNT(*) FROM portfolio_snapshots")
    if cursor.fetchone()[0] == 0:
        cursor.execute(
            "INSERT INTO portfolio_snapshots (cash, equity, daily_pl, total_pl) VALUES (?, ?, ?, ?)",
            (STARTING_CAPITAL, 0.0, 0.0, 0.0)
        )
        
    conn.commit()
    conn.close()

# --- DATABASE CRUD OPERATIONS ---

def add_trade(symbol, action, quantity, price, fee, status="FILLED"):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        "INSERT INTO trades (symbol, action, quantity, price, fee, status) VALUES (?, ?, ?, ?, ?, ?)",
        (symbol, action, quantity, price, fee, status)
    )
    trade_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return trade_id

def get_all_trades(limit=100):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM trades ORDER BY timestamp DESC LIMIT ?", (limit,))
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]

def add_decision(symbol, action, confidence, reason, approved, rejection_reason=None, certificate_hash=None):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        "INSERT INTO agent_decisions (symbol, action, confidence, reason, approved, rejection_reason, certificate_hash) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (symbol, action, confidence, reason, 1 if approved else 0, rejection_reason, certificate_hash)
    )
    conn.commit()
    conn.close()

def get_all_decisions(limit=100):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM agent_decisions ORDER BY timestamp DESC LIMIT ?", (limit,))
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]

def add_portfolio_snapshot(cash, equity, daily_pl, total_pl):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        "INSERT INTO portfolio_snapshots (cash, equity, daily_pl, total_pl) VALUES (?, ?, ?, ?)",
        (cash, equity, daily_pl, total_pl)
    )
    conn.commit()
    conn.close()

def get_latest_portfolio_snapshot():
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM portfolio_snapshots ORDER BY timestamp DESC LIMIT 1")
    row = cursor.fetchone()
    conn.close()
    if row:
        return dict(row)
    return {"cash": STARTING_CAPITAL, "equity": 0.0, "daily_pl": 0.0, "total_pl": 0.0}

def get_portfolio_snapshots(limit=30):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM portfolio_snapshots ORDER BY timestamp DESC LIMIT ?", (limit,))
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows][::-1]  # Return chronologically

def add_risk_event(event_type, message, severity):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        "INSERT INTO risk_events (event_type, message, severity) VALUES (?, ?, ?)",
        (event_type, message, severity)
    )
    conn.commit()
    conn.close()

def get_all_risk_events(limit=100):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM risk_events ORDER BY timestamp DESC LIMIT ?", (limit,))
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]

def get_calculated_positions():
    """
    Dynamically scan trades to calculate net active positions and average entry costs.
    """
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM trades WHERE status = 'FILLED' ORDER BY timestamp ASC")
    rows = cursor.fetchall()
    conn.close()
    
    positions = {}
    for row in rows:
        symbol = row["symbol"]
        action = row["action"]
        qty = row["quantity"]
        price = row["price"]
        fee = row["fee"]
        
        if symbol not in positions:
            positions[symbol] = {"quantity": 0.0, "avg_entry_price": 0.0, "total_cost": 0.0}
            
        pos = positions[symbol]
        if action == "BUY":
            new_qty = pos["quantity"] + qty
            if new_qty > 0:
                new_cost = (pos["quantity"] * pos["avg_entry_price"]) + (qty * price) + fee
                pos["avg_entry_price"] = new_cost / new_qty
            pos["quantity"] = new_qty
            pos["total_cost"] = pos["quantity"] * pos["avg_entry_price"]
        elif action == "SELL":
            new_qty = max(0.0, pos["quantity"] - qty)
            if new_qty == 0:
                pos["quantity"] = 0.0
                pos["avg_entry_price"] = 0.0
                pos["total_cost"] = 0.0
            else:
                pos["quantity"] = new_qty
                pos["total_cost"] = pos["quantity"] * pos["avg_entry_price"]
                
    # Filter out closed positions
    return {sym: pos for sym, pos in positions.items() if pos["quantity"] > 0}

def clear_database():
    """
    Perform a complete cold reset of all database records, restoring starting portfolio balance.
    """
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("DROP TABLE IF EXISTS trades")
    cursor.execute("DROP TABLE IF EXISTS agent_decisions")
    cursor.execute("DROP TABLE IF EXISTS portfolio_snapshots")
    cursor.execute("DROP TABLE IF EXISTS risk_events")
    conn.commit()
    conn.close()
    init_db()
