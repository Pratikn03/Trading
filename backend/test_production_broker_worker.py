import unittest

from backend.production.broker import AlpacaBroker, BrokerConfig, BrokerError
from backend.production.worker import TradingWorker


class ProductionBrokerWorkerTests(unittest.TestCase):
    def test_live_broker_without_credentials_fails_closed(self):
        broker = AlpacaBroker(
            BrokerConfig(
                mode="live",
                paper_api_key="paper-key",
                paper_api_secret="paper-secret",
                live_api_key="",
                live_api_secret="",
            )
        )

        with self.assertRaises(BrokerError):
            broker.assert_ready()

    def test_worker_does_not_submit_orders_when_killed(self):
        class RecordingBroker:
            submitted = False

            def get_account_snapshot(self):
                return {"equity": 400.0, "cash": 400.0}

            def submit_order(self, *_args, **_kwargs):
                self.submitted = True

        worker = TradingWorker(
            broker=RecordingBroker(),
            bot_status_getter=lambda: "killed",
            signal_provider=lambda: [{"symbol": "AAPL", "side": "BUY", "notional": 10.0}],
        )

        result = worker.run_once()

        self.assertEqual(result, "skipped:killed")
        self.assertFalse(worker.broker.submitted)


if __name__ == "__main__":
    unittest.main()
