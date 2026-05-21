from collections.abc import Callable
from typing import Any


class TradingWorker:
    def __init__(
        self,
        broker: Any,
        bot_status_getter: Callable[[], str],
        signal_provider: Callable[[], list[dict[str, Any]]],
        alert_sender: Callable[[str], None] | None = None,
    ):
        self.broker = broker
        self.bot_status_getter = bot_status_getter
        self.signal_provider = signal_provider
        self.alert_sender = alert_sender

    def run_once(self) -> str:
        status = self.bot_status_getter()
        if status == "killed":
            return "skipped:killed"
        if status == "paused":
            return "skipped:paused"

        self.broker.get_account_snapshot()
        submitted = 0
        for signal in self.signal_provider():
            self.broker.submit_order(
                signal["symbol"],
                signal["side"],
                notional=signal.get("notional"),
                quantity=signal.get("quantity"),
            )
            submitted += 1
            if self.alert_sender:
                self.alert_sender(f"Trade submitted: {signal['side']} {signal['symbol']}")
        return f"submitted:{submitted}"

