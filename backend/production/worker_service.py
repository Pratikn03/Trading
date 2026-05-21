import datetime as dt
import time
from collections.abc import Callable

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from backend.production.alerts import TelegramAlertClient
from backend.production.broker import AlpacaBroker, BrokerConfig, BrokerError
from backend.production.config import Settings
from backend.production.db import create_session_factory, init_schema
from backend.production.models import (
    BotState,
    Command,
    Decision,
    Order,
    OrderIntent,
    PortfolioSnapshot,
    PositionSnapshot,
    RiskEvent,
)
from backend.production.risk import PortfolioState, PositionState, RiskConfig, TradeProposal, verify_trade
from backend.strategy import evaluate_signals, update_price_history


def _utc_now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _session_start_equity(session: Session, current_equity: float) -> float:
    start = _utc_now().replace(hour=0, minute=0, second=0, microsecond=0)
    first_snapshot = session.scalar(
        select(PortfolioSnapshot)
        .where(PortfolioSnapshot.captured_at >= start)
        .order_by(PortfolioSnapshot.captured_at.asc())
        .limit(1)
    )
    return first_snapshot.session_start_equity if first_snapshot else current_equity


def _daily_filled_trades(session: Session) -> int:
    start = _utc_now().replace(hour=0, minute=0, second=0, microsecond=0)
    return int(
        session.scalar(
            select(func.count(Order.id)).where(Order.submitted_at >= start, Order.status.in_(["filled", "accepted", "new"]))
        )
        or 0
    )


class ProductionTradingService:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        broker: AlpacaBroker,
        alerts: TelegramAlertClient,
        risk_config: RiskConfig | None = None,
    ):
        self.session_factory = session_factory
        self.broker = broker
        self.alerts = alerts
        self.risk_config = risk_config or RiskConfig.current_equivalent()

    def ensure_state(self, session: Session) -> BotState:
        state = session.get(BotState, 1)
        if state is None:
            state = BotState(id=1, status="paused", mode="paper")
            session.add(state)
            session.flush()
        return state

    def process_commands(self, session: Session, state: BotState) -> None:
        commands = session.scalars(select(Command).where(Command.status == "pending").order_by(Command.created_at)).all()
        for command in commands:
            if command.command_type == "pause":
                state.status = "paused"
            elif command.command_type == "resume" and state.status != "killed":
                state.status = "running"
            elif command.command_type == "kill":
                state.status = "killed"
                state.killed_reason = "Manual operator kill switch"
            elif command.command_type == "close_all":
                state.status = "paused"
                session.add(RiskEvent(event_type="CLOSE_ALL_QUEUED", message="Close-all command queued", severity="WARNING"))
            command.status = "processed"
            command.processed_at = _utc_now()

    def snapshot_account(self, session: Session) -> tuple[dict[str, float], list[dict[str, float | str]], float]:
        account = self.broker.get_account_snapshot()
        positions = self.broker.get_positions()
        session_start_equity = _session_start_equity(session, account["equity"])
        session.add(
            PortfolioSnapshot(
                equity=account["equity"],
                cash=account["cash"],
                session_start_equity=session_start_equity,
                daily_pl=account["equity"] - session_start_equity,
            )
        )
        for position in positions:
            session.add(
                PositionSnapshot(
                    symbol=str(position["symbol"]),
                    quantity=float(position["quantity"]),
                    market_value=float(position["market_value"]),
                    avg_entry_price=float(position["avg_entry_price"]),
                )
            )
        return account, positions, session_start_equity

    def run_once(self) -> str:
        with self.session_factory() as session:
            state = self.ensure_state(session)
            self.process_commands(session, state)
            if state.status == "killed":
                session.commit()
                return "skipped:killed"
            if state.status == "paused":
                session.commit()
                return "skipped:paused"

            try:
                account, broker_positions, session_start_equity = self.snapshot_account(session)
            except BrokerError as exc:
                state.status = "killed"
                state.killed_reason = str(exc)
                session.add(RiskEvent(event_type="BROKER_ERROR", message=str(exc), severity="CRITICAL"))
                session.commit()
                self.alerts.send(f"TradeGuard killed after broker error: {exc}")
                return "killed:broker-error"

            positions = [
                PositionState(
                    symbol=str(position["symbol"]),
                    market_value=float(position["market_value"]),
                    quantity=float(position["quantity"]),
                )
                for position in broker_positions
            ]
            portfolio = PortfolioState(
                equity=account["equity"],
                cash=account["cash"],
                session_start_equity=session_start_equity,
                daily_filled_trades=_daily_filled_trades(session),
            )

            submitted = 0
            for symbol in self.risk_config.allowed_symbols:
                price = self.broker.get_latest_price(symbol)
                history = update_price_history(symbol, price)
                matching_position = next((position for position in positions if position.symbol == symbol), None)
                quantity_held = matching_position.quantity if matching_position else 0.0
                action, notional, confidence, reason = evaluate_signals(symbol, history, quantity_held)
                if action not in {"BUY", "SELL"}:
                    continue

                if action == "SELL":
                    notional = matching_position.market_value if matching_position else 0.0
                proposal = TradeProposal(symbol=symbol, side=action, notional=notional)
                result = verify_trade(proposal, portfolio, positions, self.risk_config)
                session.add(
                    Decision(
                        symbol=symbol,
                        action=action,
                        confidence=confidence,
                        reason=reason,
                        approved=result.approved,
                        rejection_reason=result.reason or None,
                    )
                )
                intent = OrderIntent(
                    symbol=symbol,
                    side=action,
                    notional=notional,
                    status="approved" if result.approved else "rejected",
                    verifier_reason=result.reason or None,
                )
                session.add(intent)
                session.flush()

                if result.kill_switch:
                    state.status = "killed"
                    state.killed_reason = result.reason
                    session.add(RiskEvent(event_type="RISK_KILL", message=result.reason, severity="CRITICAL"))
                    session.commit()
                    self.alerts.send(f"TradeGuard killed by risk verifier: {result.reason}")
                    return "killed:risk"
                if not result.approved:
                    continue

                order_result = self.broker.submit_order(
                    symbol,
                    action,
                    notional=notional if action == "BUY" else None,
                    quantity=matching_position.quantity if action == "SELL" and matching_position else None,
                )
                session.add(
                    Order(
                        intent_id=intent.id,
                        broker_order_id=order_result["broker_order_id"],
                        client_order_id=order_result["client_order_id"],
                        symbol=symbol,
                        side=action,
                        notional=notional if action == "BUY" else None,
                        quantity=matching_position.quantity if action == "SELL" and matching_position else None,
                        status=order_result["status"].lower(),
                    )
                )
                submitted += 1
                self.alerts.send(f"TradeGuard submitted {action} order for {symbol}")

            session.commit()
            return f"submitted:{submitted}"

    def run_forever(self, interval_seconds: int = 15, sleep_fn: Callable[[int], None] = time.sleep) -> None:
        while True:
            self.run_once()
            sleep_fn(interval_seconds)


def build_service(settings: Settings | None = None) -> ProductionTradingService:
    settings = settings or Settings.from_env()
    session_factory = create_session_factory(settings)
    init_schema(session_factory)
    broker = AlpacaBroker(
        BrokerConfig(
            mode=settings.alpaca_mode,
            paper_api_key=settings.alpaca_paper_api_key,
            paper_api_secret=settings.alpaca_paper_api_secret,
            live_api_key=settings.alpaca_live_api_key,
            live_api_secret=settings.alpaca_live_api_secret,
        )
    )
    alerts = TelegramAlertClient(settings.telegram_bot_token, settings.telegram_chat_id)
    return ProductionTradingService(session_factory=session_factory, broker=broker, alerts=alerts)

