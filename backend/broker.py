import time
from datetime import datetime
import random
from backend.config import (
    ALPACA_API_KEY, ALPACA_API_SECRET, ALPACA_PAPER,
    STARTING_CAPITAL, ALLOWED_ASSETS
)
from backend import database

# In-memory store for active stock price walks in Sandbox Mode
# Initialized to realistic current baseline prices
SANDBOX_PRICES = {
    "SPY": 525.40,
    "QQQ": 442.80,
    "AAPL": 189.50,
    "MSFT": 418.20,
    "NVDA": 915.60
}

# Drift and Volatility vectors for stock price walks
SANDBOX_PARAMS = {
    "SPY": {"drift": 0.0001, "volatility": 0.001},
    "QQQ": {"drift": 0.00015, "volatility": 0.0015},
    "AAPL": {"drift": 0.0002, "volatility": 0.002},
    "MSFT": {"drift": 0.00018, "volatility": 0.0018},
    "NVDA": {"drift": 0.0003, "volatility": 0.0035}
}

class BrokerInterface:
    def __init__(self):
        self.use_alpaca = bool(ALPACA_API_KEY and ALPACA_API_SECRET)
        self.alpaca_trading_client = None
        self.alpaca_data_client = None
        
        if self.use_alpaca:
            try:
                from alpaca.trading.client import TradingClient
                from alpaca.data.historical import StockHistoricalDataClient
                self.alpaca_trading_client = TradingClient(
                    ALPACA_API_KEY, ALPACA_API_SECRET, paper=ALPACA_PAPER
                )
                self.alpaca_data_client = StockHistoricalDataClient(
                    ALPACA_API_KEY, ALPACA_API_SECRET
                )
            except Exception as e:
                self.use_alpaca = False
                database.add_risk_event(
                    "BROKER_ERROR",
                    f"Failed to initialize Alpaca client: {str(e)}. Defaulting to Simulated Sandbox.",
                    "WARNING"
                )

    def is_sandbox(self):
        return not self.use_alpaca

    def get_latest_price(self, symbol: str) -> float:
        """
        Fetch the current spot price of the symbol.
        In sandbox mode, tick the price forward with a geometric Brownian random walk.
        """
        if symbol not in ALLOWED_ASSETS:
            raise ValueError(f"Asset {symbol} is not supported.")
            
        if self.use_alpaca:
            try:
                from alpaca.data.requests import StockLatestQuoteRequest
                request_params = StockLatestQuoteRequest(symbol_or_symbols=symbol)
                latest_quote = self.alpaca_data_client.get_stock_latest_quote(request_params)
                return float(latest_quote[symbol].ask_price)
            except Exception as e:
                # Fallback to sandbox if API call fails
                return SANDBOX_PRICES[symbol]
        else:
            # Sandbox random walk step
            params = SANDBOX_PARAMS[symbol]
            current_price = SANDBOX_PRICES[symbol]
            
            # Geometric Brownian Motion step
            dt = 1.0
            z = random.gauss(0, 1)
            drift_term = (params["drift"] - 0.5 * (params["volatility"] ** 2)) * dt
            shock_term = params["volatility"] * (dt ** 0.5) * z
            next_price = current_price * (2.71828 ** (drift_term + shock_term))
            
            # Make sure it stays positive
            next_price = max(1.0, next_price)
            SANDBOX_PRICES[symbol] = round(next_price, 2)
            return SANDBOX_PRICES[symbol]

    def get_portfolio_balances(self) -> dict:
        """
        Returns a dict containing:
        - cash: available cash
        - equity: total current asset value
        - net_worth: cash + equity
        - daily_pl: today's profit/loss
        - total_pl: total profit/loss since starting
        """
        if self.use_alpaca:
            try:
                account = self.alpaca_trading_client.get_account()
                cash = float(account.cash)
                equity = float(account.equity)
                # Compute daily PnL
                daily_pl = float(account.equity) - float(account.last_equity)
                total_pl = float(account.equity) - STARTING_CAPITAL
                return {
                    "cash": round(cash, 2),
                    "equity": round(equity - cash, 2),
                    "net_worth": round(equity, 2),
                    "daily_pl": round(daily_pl, 2),
                    "total_pl": round(total_pl, 2)
                }
            except Exception as e:
                # Fallback to local DB snapshots
                pass
                
        # Sandbox calculation using SQLite DB
        snapshot = database.get_latest_portfolio_snapshot()
        positions = database.get_calculated_positions()
        
        # Calculate current equity based on active spot prices
        equity = 0.0
        for sym, pos in positions.items():
            current_price = SANDBOX_PRICES[sym]
            equity += pos["quantity"] * current_price
            
        cash = snapshot["cash"]
        net_worth = cash + equity
        total_pl = net_worth - STARTING_CAPITAL
        
        # Calculate daily PL based on start-of-day snapshot or historical snapshots
        daily_pl = total_pl  # Simplify sandbox: daily_pl equals total PnL
        
        return {
            "cash": round(cash, 2),
            "equity": round(equity, 2),
            "net_worth": round(net_worth, 2),
            "daily_pl": round(daily_pl, 2),
            "total_pl": round(total_pl, 2)
        }

    def get_open_positions(self) -> list:
        """
        Returns a list of active positions:
        - symbol, quantity, avg_entry_price, current_price, market_value, pnl, pnl_pct
        """
        if self.use_alpaca:
            try:
                alpaca_positions = self.alpaca_trading_client.get_all_positions()
                positions = []
                for p in alpaca_positions:
                    positions.append({
                        "symbol": p.symbol,
                        "quantity": float(p.qty),
                        "avg_entry_price": float(p.avg_entry_price),
                        "current_price": float(p.current_price),
                        "market_value": float(p.market_value),
                        "pnl": float(p.unrealized_pl),
                        "pnl_pct": float(p.unrealized_plpc) * 100
                    })
                return positions
            except Exception:
                pass
                
        # Sandbox positions from SQLite
        db_positions = database.get_calculated_positions()
        positions = []
        for sym, pos in db_positions.items():
            qty = pos["quantity"]
            avg_entry = pos["avg_entry_price"]
            current_price = SANDBOX_PRICES[sym]
            market_val = qty * current_price
            cost_basis = qty * avg_entry
            pnl = market_val - cost_basis
            pnl_pct = (pnl / cost_basis * 100) if cost_basis > 0 else 0.0
            
            positions.append({
                "symbol": sym,
                "quantity": round(qty, 4),
                "avg_entry_price": round(avg_entry, 2),
                "current_price": round(current_price, 2),
                "market_value": round(market_val, 2),
                "pnl": round(pnl, 2),
                "pnl_pct": round(pnl_pct, 2)
            })
        return positions

    def execute_order(self, symbol: str, action: str, amount_usd: float) -> dict:
        """
        Submits a BUY or SELL order.
        For simplicity, order size is specified in USD amount.
        Returns a dict describing the outcome of the trade.
        """
        price = self.get_latest_price(symbol)
        commission_pct = 0.0005  # 0.05% broker fee
        
        if action == "BUY":
            fee = amount_usd * commission_pct
            net_amount = amount_usd - fee
            qty = net_amount / price
        else:  # SELL
            # For SELL, liquidate the entire open position
            positions = self.get_open_positions()
            matching = [p for p in positions if p["symbol"] == symbol]
            if not matching:
                raise ValueError(f"No open position in {symbol} to sell.")
            qty = matching[0]["quantity"]
            gross_val = qty * price
            fee = gross_val * commission_pct
            amount_usd = gross_val
            net_amount = gross_val - fee
            
        if self.use_alpaca:
            try:
                from alpaca.trading.requests import MarketOrderRequest
                from alpaca.trading.enums import OrderSide, TimeInForce
                side = OrderSide.BUY if action == "BUY" else OrderSide.SELL
                
                # Fractional shares or cash-amount orders supported by Alpaca
                order_data = MarketOrderRequest(
                    symbol=symbol,
                    qty=qty if action == "SELL" else None,
                    notional=amount_usd if action == "BUY" else None,
                    side=side,
                    time_in_force=TimeInForce.DAY
                )
                order = self.alpaca_trading_client.submit_order(order_data)
                
                # Record in local DB
                trade_id = database.add_trade(
                    symbol=symbol,
                    action=action,
                    quantity=qty,
                    price=price,
                    fee=fee,
                    status="FILLED" # Simple sync mock fill
                )
                
                # Update portfolio snapshots
                balances = self.get_portfolio_balances()
                database.add_portfolio_snapshot(
                    cash=balances["cash"],
                    equity=balances["equity"],
                    daily_pl=balances["daily_pl"],
                    total_pl=balances["total_pl"]
                )
                
                return {
                    "success": True,
                    "trade_id": trade_id,
                    "symbol": symbol,
                    "action": action,
                    "quantity": qty,
                    "price": price,
                    "fee": fee,
                    "message": f"Successfully executed Alpaca order for {symbol}."
                }
            except Exception as e:
                database.add_risk_event(
                    "ORDER_EXECUTION_FAILED",
                    f"Alpaca order execution failed for {symbol}: {str(e)}",
                    "CRITICAL"
                )
                raise e
                
        # --- Simulated Sandbox Execution ---
        snapshot = database.get_latest_portfolio_snapshot()
        cash = snapshot["cash"]
        
        if action == "BUY":
            if cash < amount_usd:
                raise ValueError(f"Insufficient cash balance ${cash:.2f} for trade of ${amount_usd:.2f}")
                
            # Record BUY trade
            trade_id = database.add_trade(
                symbol=symbol,
                action="BUY",
                quantity=qty,
                price=price,
                fee=fee,
                status="FILLED"
            )
            
            # Update snapshot
            new_cash = cash - amount_usd
            
        else:  # SELL
            # Record SELL trade
            trade_id = database.add_trade(
                symbol=symbol,
                action="SELL",
                quantity=qty,
                price=price,
                fee=fee,
                status="FILLED"
            )
            
            # Update snapshot
            new_cash = cash + net_amount
            
        # Log to snapshot table
        # We calculate dynamic stats to write a new snapshot immediately
        database.add_trade_status = "FILLED" # Mock
        
        # Recalculate balances
        positions_calc = database.get_calculated_positions()
        equity_calc = 0.0
        for s, p in positions_calc.items():
            equity_calc += p["quantity"] * SANDBOX_PRICES[s]
            
        net_worth = new_cash + equity_calc
        total_pl = net_worth - STARTING_CAPITAL
        daily_pl = total_pl
        
        database.add_portfolio_snapshot(
            cash=round(new_cash, 2),
            equity=round(equity_calc, 2),
            daily_pl=round(daily_pl, 2),
            total_pl=round(total_pl, 2)
        )
        
        return {
            "success": True,
            "trade_id": trade_id,
            "symbol": symbol,
            "action": action,
            "quantity": round(qty, 4),
            "price": round(price, 2),
            "fee": round(fee, 2),
            "message": f"Successfully filled simulated {action} order for {symbol} in sandbox."
        }
