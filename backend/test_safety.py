import os
import sys
import unittest
import tempfile
import datetime
from unittest.mock import patch

# 1. Set up test database path before importing other modules
db_fd, temp_db_path = tempfile.mkstemp(suffix=".db")
os.close(db_fd)

# Add parent directory to sys.path so we can import backend packages correctly
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import backend.config
backend.config.DB_PATH = temp_db_path

from backend import database, verifier

class TestSafetyShield(unittest.TestCase):
    def setUp(self):
        # Initialize test database for each run
        database.clear_database()
        
        # Default mock balances that pass all validation rules
        self.default_balances = {
            "cash": 300.00,
            "equity": 100.00,
            "net_worth": 400.00,
            "daily_pl": 0.00,
            "total_pl": 0.00
        }
        # Default mock open positions (all within limits)
        self.default_positions = [
            {"symbol": "AAPL", "quantity": 0.1, "avg_entry_price": 190.00, "market_value": 19.00}
        ]

    def tearDown(self):
        pass

    @classmethod
    def tearDownClass(cls):
        # Clean up the temporary database file after all tests complete
        if os.path.exists(temp_db_path):
            try:
                os.remove(temp_db_path)
            except OSError:
                pass

    def test_allowed_assets_check(self):
        """Rule 1: Verify allowed assets filter matches our conservative universe."""
        # Allowed assets should pass
        for symbol in ["SPY", "QQQ", "AAPL", "MSFT", "NVDA"]:
            approved, reason, cert = verifier.verify_trade_proposal(
                symbol=symbol,
                action="BUY",
                amount_usd=10.0,
                balances=self.default_balances,
                open_positions=[], # Use empty to avoid position limits
                is_sandbox=True
            )
            self.assertTrue(approved, f"Allowed asset {symbol} should pass checks. Reason: {reason}")
            self.assertTrue(len(cert) > 0, "Approved trade must yield a safety certificate hash.")

        # Forbidden assets should be rejected
        for symbol in ["TSLA", "BTC", "ETH", "AMZN", "NFLX"]:
            approved, reason, cert = verifier.verify_trade_proposal(
                symbol=symbol,
                action="BUY",
                amount_usd=10.0,
                balances=self.default_balances,
                open_positions=[],
                is_sandbox=True
            )
            self.assertFalse(approved, f"Forbidden asset {symbol} should be rejected.")
            self.assertIn("forbidden", reason.lower())
            self.assertEqual(cert, "")
            
            # Verify risk event was logged to SQLite
            events = database.get_all_risk_events()
            self.assertTrue(any(e["event_type"] == "SAFETY_VIOLATION" and symbol in e["message"] for e in events))

    def test_single_trade_size_limit(self):
        """Rule 2: Any single order cannot exceed $25."""
        # $25.00 should pass (use empty positions so we don't hit position limits)
        approved, reason, cert = verifier.verify_trade_proposal(
            symbol="AAPL",
            action="BUY",
            amount_usd=25.00,
            balances=self.default_balances,
            open_positions=[],
            is_sandbox=True
        )
        self.assertTrue(approved, f"Failed for $25.00: {reason}")
        self.assertNotEqual(cert, "")

        # $25.01 should fail
        approved, reason, cert = verifier.verify_trade_proposal(
            symbol="AAPL",
            action="BUY",
            amount_usd=25.01,
            balances=self.default_balances,
            open_positions=[],
            is_sandbox=True
        )
        self.assertFalse(approved)
        self.assertIn("exceeds strict limit", reason)
        self.assertEqual(cert, "")

        # SELL orders should bypass this check (allowing liquidating entire position at once)
        approved, reason, cert = verifier.verify_trade_proposal(
            symbol="AAPL",
            action="SELL",
            amount_usd=35.00,
            balances=self.default_balances,
            open_positions=self.default_positions,
            is_sandbox=True
        )
        self.assertTrue(approved)

    def test_max_position_limit(self):
        """Rule 3: Total holdings in any single asset cannot exceed $40."""
        # Hold $19.00 AAPL, buy $20.00 -> total $39.00 (under $40 limit)
        approved, reason, cert = verifier.verify_trade_proposal(
            symbol="AAPL",
            action="BUY",
            amount_usd=20.00,
            balances=self.default_balances,
            open_positions=self.default_positions,
            is_sandbox=True
        )
        self.assertTrue(approved)

        # Hold $19.00 AAPL, buy $22.00 -> total $41.00 (violates $40 limit)
        approved, reason, cert = verifier.verify_trade_proposal(
            symbol="AAPL",
            action="BUY",
            amount_usd=22.00,
            balances=self.default_balances,
            open_positions=self.default_positions,
            is_sandbox=True
        )
        self.assertFalse(approved)
        self.assertIn("position value", reason)
        self.assertEqual(cert, "")

    def test_daily_loss_check(self):
        """Rule 4: Trading halts if cumulative daily loss <= -$10."""
        # Loss of $9.99 is allowed
        balances = self.default_balances.copy()
        balances["daily_pl"] = -9.99
        approved, reason, cert = verifier.verify_trade_proposal(
            symbol="AAPL",
            action="BUY",
            amount_usd=10.00,
            balances=balances,
            open_positions=self.default_positions,
            is_sandbox=True
        )
        self.assertTrue(approved)

        # Loss of $10.00 is blocked and triggers shutdown
        balances["daily_pl"] = -10.00
        approved, reason, cert = verifier.verify_trade_proposal(
            symbol="AAPL",
            action="BUY",
            amount_usd=10.00,
            balances=balances,
            open_positions=self.default_positions,
            is_sandbox=True
        )
        self.assertFalse(approved)
        self.assertIn("exceeds allowance", reason)
        self.assertEqual(cert, "")

        # Verify a CRITICAL shutdown event was logged
        events = database.get_all_risk_events()
        self.assertTrue(any(e["event_type"] == "SHUTDOWN" and "daily loss" in e["message"] for e in events))

    def test_drawdown_threshold_check(self):
        """Rule 5: Net worth dropping below $370 triggers shutdown."""
        # Net worth $370.01 passes
        balances = self.default_balances.copy()
        balances["net_worth"] = 370.01
        approved, reason, cert = verifier.verify_trade_proposal(
            symbol="AAPL",
            action="BUY",
            amount_usd=10.00,
            balances=balances,
            open_positions=self.default_positions,
            is_sandbox=True
        )
        self.assertTrue(approved)

        # Net worth $370.00 fails
        balances["net_worth"] = 370.00
        approved, reason, cert = verifier.verify_trade_proposal(
            symbol="AAPL",
            action="BUY",
            amount_usd=10.00,
            balances=balances,
            open_positions=self.default_positions,
            is_sandbox=True
        )
        self.assertFalse(approved)
        self.assertIn("drawdown buffer", reason)
        self.assertEqual(cert, "")

    def test_max_daily_trades(self):
        """Rule 6: Maximum of 3 successful filled executions per day."""
        # 0 filled trades today -> passes
        approved, reason, cert = verifier.verify_trade_proposal(
            symbol="AAPL",
            action="BUY",
            amount_usd=10.00,
            balances=self.default_balances,
            open_positions=[],
            is_sandbox=True
        )
        self.assertTrue(approved)

        # Log 3 filled trades to the database for today
        database.add_trade("AAPL", "BUY", 0.05, 190.00, 0.01, status="FILLED")
        database.add_trade("AAPL", "SELL", 0.05, 191.00, 0.01, status="FILLED")
        database.add_trade("AAPL", "BUY", 0.05, 190.00, 0.01, status="FILLED")

        # Now proposal should be blocked
        approved, reason, cert = verifier.verify_trade_proposal(
            symbol="AAPL",
            action="BUY",
            amount_usd=10.00,
            balances=self.default_balances,
            open_positions=[],
            is_sandbox=True
        )
        self.assertFalse(approved)
        self.assertIn("limit of 3 trades", reason)
        self.assertEqual(cert, "")

    def test_minimum_cash_reserve(self):
        """Rule 7: Restricts purchases if cash drops below $100."""
        # Cash $110, buy $10 -> remains $100 -> passes
        balances = self.default_balances.copy()
        balances["cash"] = 110.00
        approved, reason, cert = verifier.verify_trade_proposal(
            symbol="AAPL",
            action="BUY",
            amount_usd=10.00,
            balances=balances,
            open_positions=[],
            is_sandbox=True
        )
        self.assertTrue(approved)

        # Cash $110, buy $10.01 -> remains $99.99 < $100 -> fails
        approved, reason, cert = verifier.verify_trade_proposal(
            symbol="AAPL",
            action="BUY",
            amount_usd=10.01,
            balances=balances,
            open_positions=[],
            is_sandbox=True
        )
        self.assertFalse(approved)
        self.assertIn("breaching minimum reserve", reason)
        self.assertEqual(cert, "")

    @patch('backend.verifier.get_est_time')
    def test_market_session_check(self, mock_est_time):
        """Rule 8: US market hours session check (Mon-Fri 9:30 AM - 4:00 PM EST)."""
        # Wednesday 10:00 AM (Active Session)
        mock_est_time.return_value = datetime.datetime(2026, 5, 20, 10, 0, 0, tzinfo=datetime.timezone.utc)
        
        # When is_sandbox is False, it enforces hours. Let's test verifier functions directly first:
        approved, msg = verifier.is_market_hours(force_open_in_sandbox=False)
        self.assertTrue(approved)
        
        # Saturday 12:00 PM (Weekend Closed)
        mock_est_time.return_value = datetime.datetime(2026, 5, 23, 12, 0, 0, tzinfo=datetime.timezone.utc)
        approved, msg = verifier.is_market_hours(force_open_in_sandbox=False)
        self.assertFalse(approved)
        self.assertIn("Weekend closed", msg)

        # Wednesday 8:00 AM (Before Hours)
        mock_est_time.return_value = datetime.datetime(2026, 5, 20, 8, 0, 0, tzinfo=datetime.timezone.utc)
        approved, msg = verifier.is_market_hours(force_open_in_sandbox=False)
        self.assertFalse(approved)
        self.assertIn("Outside market hours", msg)

    @patch('backend.verifier.get_est_time')
    def test_cooloff_zones_check(self, mock_est_time):
        """Rule 9: Opening and closing volatility cool-off zone buffers (9:30-9:40 AM and 3:50-4:00 PM)."""
        # Wednesday 9:35 AM (Within first 10 mins cool-off)
        mock_est_time.return_value = datetime.datetime(2026, 5, 20, 9, 35, 0, tzinfo=datetime.timezone.utc)
        approved, msg = verifier.is_outside_cooloff_zones(force_open_in_sandbox=False)
        self.assertFalse(approved)
        self.assertIn("Opening Volatility Cool-Off", msg)

        # Wednesday 3:55 PM (Within last 10 mins cool-off)
        mock_est_time.return_value = datetime.datetime(2026, 5, 20, 15, 55, 0, tzinfo=datetime.timezone.utc)
        approved, msg = verifier.is_outside_cooloff_zones(force_open_in_sandbox=False)
        self.assertFalse(approved)
        self.assertIn("Liquidations Volatility Cool-Off", msg)

        # Wednesday 10:00 AM (Outside cool-offs)
        mock_est_time.return_value = datetime.datetime(2026, 5, 20, 10, 0, 0, tzinfo=datetime.timezone.utc)
        approved, msg = verifier.is_outside_cooloff_zones(force_open_in_sandbox=False)
        self.assertTrue(approved)

if __name__ == "__main__":
    unittest.main()
