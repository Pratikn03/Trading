import datetime as dt
from dataclasses import dataclass
from zoneinfo import ZoneInfo


NEW_YORK = ZoneInfo("America/New_York")


@dataclass(frozen=True)
class RiskConfig:
    max_order_pct: float
    max_position_pct: float
    max_daily_loss_pct: float
    max_drawdown_pct: float
    min_cash_reserve_pct: float
    max_daily_trades: int
    allowed_symbols: tuple[str, ...] = ("SPY", "QQQ", "AAPL", "MSFT", "NVDA")

    @classmethod
    def current_equivalent(cls) -> "RiskConfig":
        return cls(
            max_order_pct=0.0625,
            max_position_pct=0.10,
            max_daily_loss_pct=0.025,
            max_drawdown_pct=0.075,
            min_cash_reserve_pct=0.25,
            max_daily_trades=3,
        )


@dataclass(frozen=True)
class PortfolioState:
    equity: float
    cash: float
    session_start_equity: float
    daily_filled_trades: int
    high_watermark_equity: float | None = None


@dataclass(frozen=True)
class PositionState:
    symbol: str
    market_value: float
    quantity: float


@dataclass(frozen=True)
class TradeProposal:
    symbol: str
    side: str
    notional: float


@dataclass(frozen=True)
class VerificationResult:
    approved: bool
    reason: str = ""
    kill_switch: bool = False


def is_market_open_at(now: dt.datetime) -> tuple[bool, str]:
    if now.tzinfo is None:
        now = now.replace(tzinfo=dt.timezone.utc)
    local = now.astimezone(NEW_YORK)

    if local.weekday() >= 5:
        return False, f"Weekend closed ({local.strftime('%A %H:%M %Z')})"

    session_open = local.replace(hour=9, minute=30, second=0, microsecond=0)
    open_cooloff_end = local.replace(hour=9, minute=40, second=0, microsecond=0)
    close_cooloff_start = local.replace(hour=15, minute=50, second=0, microsecond=0)
    session_close = local.replace(hour=16, minute=0, second=0, microsecond=0)

    if local < session_open or local > session_close:
        return False, f"Outside market hours ({local.strftime('%H:%M:%S %Z')})"
    if session_open <= local < open_cooloff_end:
        return False, "Opening cool-off window active (09:30-09:40 America/New_York)"
    if close_cooloff_start < local <= session_close:
        return False, "Closing cool-off window active (15:50-16:00 America/New_York)"
    return True, "Within regular market session"


def verify_trade(
    proposal: TradeProposal,
    portfolio: PortfolioState,
    positions: list[PositionState],
    config: RiskConfig,
    now: dt.datetime | None = None,
) -> VerificationResult:
    side = proposal.side.upper()
    now = now or dt.datetime.now(dt.timezone.utc)

    if proposal.symbol not in config.allowed_symbols:
        return VerificationResult(False, f"Asset {proposal.symbol} is not in the allowed production universe")
    if side not in {"BUY", "SELL"}:
        return VerificationResult(False, f"Unsupported side {proposal.side}")

    daily_loss = portfolio.session_start_equity - portfolio.equity
    max_daily_loss = portfolio.session_start_equity * config.max_daily_loss_pct
    if daily_loss >= max_daily_loss:
        return VerificationResult(False, f"Daily loss ${daily_loss:.2f} reached limit ${max_daily_loss:.2f}", True)

    high_watermark = portfolio.high_watermark_equity or portfolio.session_start_equity
    drawdown = high_watermark - portfolio.equity
    max_drawdown = high_watermark * config.max_drawdown_pct
    if drawdown >= max_drawdown:
        return VerificationResult(False, f"Max drawdown ${drawdown:.2f} reached limit ${max_drawdown:.2f}", True)

    if portfolio.daily_filled_trades >= config.max_daily_trades:
        return VerificationResult(False, f"Daily trade count reached {config.max_daily_trades}")

    hours_ok, hours_reason = is_market_open_at(now)
    if not hours_ok:
        return VerificationResult(False, hours_reason)

    if side == "BUY":
        max_order = portfolio.equity * config.max_order_pct
        if proposal.notional > max_order:
            return VerificationResult(False, f"Proposed notional exceeds max order limit ${max_order:.2f}")

        current_position_value = sum(p.market_value for p in positions if p.symbol == proposal.symbol)
        max_position = portfolio.equity * config.max_position_pct
        if current_position_value + proposal.notional > max_position:
            return VerificationResult(False, f"Position value would exceed max position limit ${max_position:.2f}")

        min_cash = portfolio.equity * config.min_cash_reserve_pct
        if portfolio.cash - proposal.notional < min_cash:
            return VerificationResult(False, f"Order would breach minimum cash reserve ${min_cash:.2f}")

    return VerificationResult(True)

