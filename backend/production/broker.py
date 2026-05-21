import uuid
from dataclasses import dataclass
from typing import Any


class BrokerError(RuntimeError):
    pass


@dataclass(frozen=True)
class BrokerConfig:
    mode: str
    paper_api_key: str
    paper_api_secret: str
    live_api_key: str
    live_api_secret: str


class AlpacaBroker:
    def __init__(self, config: BrokerConfig):
        self.config = config
        self._trading_client = None
        self._data_client = None

    def _credentials(self) -> tuple[str, str, bool]:
        mode = self.config.mode.lower()
        if mode == "paper":
            return self.config.paper_api_key, self.config.paper_api_secret, True
        if mode == "live":
            return self.config.live_api_key, self.config.live_api_secret, False
        raise BrokerError(f"Unsupported Alpaca mode: {self.config.mode}")

    def assert_ready(self) -> None:
        api_key, api_secret, _paper = self._credentials()
        if not api_key or not api_secret:
            raise BrokerError(f"Missing Alpaca {self.config.mode} credentials")

    def client(self) -> Any:
        self.assert_ready()
        if self._trading_client is None:
            from alpaca.trading.client import TradingClient

            api_key, api_secret, paper = self._credentials()
            self._trading_client = TradingClient(api_key, api_secret, paper=paper)
        return self._trading_client

    def data_client(self) -> Any:
        self.assert_ready()
        if self._data_client is None:
            from alpaca.data.historical import StockHistoricalDataClient

            api_key, api_secret, _paper = self._credentials()
            self._data_client = StockHistoricalDataClient(api_key, api_secret)
        return self._data_client

    def get_account_snapshot(self) -> dict[str, float]:
        try:
            account = self.client().get_account()
            return {"equity": float(account.equity), "cash": float(account.cash)}
        except Exception as exc:
            raise BrokerError(f"Alpaca account snapshot failed: {exc}") from exc

    def get_positions(self) -> list[dict[str, float | str]]:
        try:
            positions = []
            for position in self.client().get_all_positions():
                positions.append(
                    {
                        "symbol": position.symbol,
                        "quantity": float(position.qty),
                        "market_value": float(position.market_value),
                        "avg_entry_price": float(position.avg_entry_price),
                    }
                )
            return positions
        except Exception as exc:
            raise BrokerError(f"Alpaca position fetch failed: {exc}") from exc

    def get_latest_price(self, symbol: str) -> float:
        try:
            from alpaca.data.requests import StockLatestQuoteRequest

            request = StockLatestQuoteRequest(symbol_or_symbols=symbol)
            quotes = self.data_client().get_stock_latest_quote(request)
            quote = quotes[symbol]
            ask = float(getattr(quote, "ask_price", 0.0) or 0.0)
            bid = float(getattr(quote, "bid_price", 0.0) or 0.0)
            if ask > 0 and bid > 0:
                return (ask + bid) / 2
            if ask > 0:
                return ask
            if bid > 0:
                return bid
            raise BrokerError(f"No usable quote price for {symbol}")
        except BrokerError:
            raise
        except Exception as exc:
            raise BrokerError(f"Alpaca latest price failed for {symbol}: {exc}") from exc

    def submit_order(self, symbol: str, side: str, notional: float | None = None, quantity: float | None = None) -> dict[str, str]:
        self.assert_ready()
        if not notional and not quantity:
            raise BrokerError("Order requires notional or quantity")

        try:
            from alpaca.trading.enums import OrderSide, TimeInForce
            from alpaca.trading.requests import MarketOrderRequest

            client_order_id = f"tg-{uuid.uuid4().hex}"
            order_data = MarketOrderRequest(
                symbol=symbol,
                side=OrderSide.BUY if side.upper() == "BUY" else OrderSide.SELL,
                time_in_force=TimeInForce.DAY,
                notional=notional if side.upper() == "BUY" else None,
                qty=quantity if side.upper() == "SELL" else None,
                client_order_id=client_order_id,
            )
            order = self.client().submit_order(order_data)
            return {
                "broker_order_id": str(order.id),
                "client_order_id": client_order_id,
                "status": str(order.status),
            }
        except Exception as exc:
            raise BrokerError(f"Alpaca order submission failed: {exc}") from exc
