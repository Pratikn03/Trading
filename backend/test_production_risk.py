import datetime as dt
import unittest

from backend.production.risk import (
    PortfolioState,
    PositionState,
    RiskConfig,
    TradeProposal,
    is_market_open_at,
    verify_trade,
)


class ProductionRiskTests(unittest.TestCase):
    def setUp(self):
        self.config = RiskConfig.current_equivalent()
        self.portfolio = PortfolioState(
            equity=400.0,
            cash=300.0,
            session_start_equity=400.0,
            daily_filled_trades=0,
        )

    def test_current_equivalent_percent_limits(self):
        self.assertEqual(self.config.max_order_pct, 0.0625)
        self.assertEqual(self.config.max_position_pct, 0.10)
        self.assertEqual(self.config.max_daily_loss_pct, 0.025)
        self.assertEqual(self.config.max_drawdown_pct, 0.075)
        self.assertEqual(self.config.min_cash_reserve_pct, 0.25)
        self.assertEqual(self.config.max_daily_trades, 3)

    def test_buy_is_rejected_when_order_exceeds_equity_percent_limit(self):
        result = verify_trade(
            TradeProposal(symbol="AAPL", side="BUY", notional=26.0),
            self.portfolio,
            [],
            self.config,
            now=dt.datetime(2026, 5, 20, 15, 0, tzinfo=dt.timezone.utc),
        )

        self.assertFalse(result.approved)
        self.assertFalse(result.kill_switch)
        self.assertIn("max order", result.reason.lower())

    def test_buy_is_rejected_when_position_would_exceed_equity_percent_limit(self):
        result = verify_trade(
            TradeProposal(symbol="AAPL", side="BUY", notional=22.0),
            self.portfolio,
            [PositionState(symbol="AAPL", market_value=19.0, quantity=0.1)],
            self.config,
            now=dt.datetime(2026, 5, 20, 15, 0, tzinfo=dt.timezone.utc),
        )

        self.assertFalse(result.approved)
        self.assertIn("position", result.reason.lower())

    def test_daily_loss_breach_rejects_and_requests_kill_switch(self):
        portfolio = PortfolioState(
            equity=389.99,
            cash=300.0,
            session_start_equity=400.0,
            daily_filled_trades=0,
        )

        result = verify_trade(
            TradeProposal(symbol="AAPL", side="BUY", notional=10.0),
            portfolio,
            [],
            self.config,
            now=dt.datetime(2026, 5, 20, 15, 0, tzinfo=dt.timezone.utc),
        )

        self.assertFalse(result.approved)
        self.assertTrue(result.kill_switch)
        self.assertIn("daily loss", result.reason.lower())

    def test_market_hours_use_new_york_daylight_saving_time(self):
        # May 20, 2026 13:35 UTC is 09:35 in New York, inside the opening cool-off.
        open_cooloff = dt.datetime(2026, 5, 20, 13, 35, tzinfo=dt.timezone.utc)
        ok, reason = is_market_open_at(open_cooloff)
        self.assertFalse(ok)
        self.assertIn("cool-off", reason.lower())

        # May 20, 2026 14:00 UTC is 10:00 in New York, valid regular session.
        regular_session = dt.datetime(2026, 5, 20, 14, 0, tzinfo=dt.timezone.utc)
        ok, reason = is_market_open_at(regular_session)
        self.assertTrue(ok, reason)

        # May 20, 2026 20:01 UTC is 16:01 in New York, after close.
        after_close = dt.datetime(2026, 5, 20, 20, 1, tzinfo=dt.timezone.utc)
        ok, reason = is_market_open_at(after_close)
        self.assertFalse(ok)
        self.assertIn("outside", reason.lower())


if __name__ == "__main__":
    unittest.main()
