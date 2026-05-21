import { useEffect, useMemo, useRef, useState } from "react";
import { createChart, LineSeries, type IChartApi, type LineData, type UTCTimestamp } from "lightweight-charts";
import { ApiClient, type BotState, type History, type Portfolio, type Position } from "./api";

type AuthStage = "password" | "totp" | "app";

function formatCurrency(value: number) {
  return value.toLocaleString(undefined, { style: "currency", currency: "USD" });
}

function PriceChart({ prices }: { prices: number[] }) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<IChartApi | null>(null);

  useEffect(() => {
    if (!containerRef.current || chartRef.current) return;
    chartRef.current = createChart(containerRef.current, {
      height: 260,
      layout: { background: { color: "#ffffff" }, textColor: "#334155" },
      grid: { vertLines: { color: "#e2e8f0" }, horzLines: { color: "#e2e8f0" } },
      rightPriceScale: { borderColor: "#cbd5e1" },
      timeScale: { borderColor: "#cbd5e1" }
    });
    return () => {
      chartRef.current?.remove();
      chartRef.current = null;
    };
  }, []);

  useEffect(() => {
    if (!chartRef.current) return;
    const series = chartRef.current.addSeries(LineSeries, { color: "#2563eb", lineWidth: 2 });
    const start = Math.floor(Date.now() / 1000) - prices.length * 60;
    const data: LineData[] = prices.map((price, index) => ({
      time: (start + index * 60) as UTCTimestamp,
      value: price
    }));
    series.setData(data);
    chartRef.current.timeScale().fitContent();
    return () => {
      chartRef.current?.removeSeries(series);
    };
  }, [prices]);

  return <div className="chart" ref={containerRef} aria-label="Market price chart" />;
}

export function App() {
  const api = useMemo(() => new ApiClient(), []);
  const [stage, setStage] = useState<AuthStage>("password");
  const [username, setUsername] = useState("operator");
  const [password, setPassword] = useState("");
  const [totp, setTotp] = useState("");
  const [error, setError] = useState("");
  const [botState, setBotState] = useState<BotState>({ status: "unknown", mode: "paper", killed_reason: null });
  const [portfolio, setPortfolio] = useState<Portfolio>({ equity: 0, cash: 0, daily_pl: 0 });
  const [positions, setPositions] = useState<Position[]>([]);
  const [history, setHistory] = useState<History>({ decisions: [], risk_events: [] });
  const [prices, setPrices] = useState<number[]>([]);
  const [selectedSymbol, setSelectedSymbol] = useState("AAPL");
  const [confirmation, setConfirmation] = useState("");

  async function refresh() {
    const [nextBotState, nextPortfolio, nextPositions, nextHistory, nextMarket] = await Promise.all([
      api.botState(),
      api.portfolio(),
      api.positions(),
      api.history(),
      api.market(selectedSymbol)
    ]);
    setBotState(nextBotState);
    setPortfolio(nextPortfolio);
    setPositions(nextPositions);
    setHistory(nextHistory);
    setPrices(nextMarket.prices);
  }

  useEffect(() => {
    if (stage !== "app") return;
    refresh().catch((err: Error) => setError(err.message));
    const timer = window.setInterval(() => {
      refresh().catch((err: Error) => setError(err.message));
    }, 5000);
    return () => window.clearInterval(timer);
  }, [stage, selectedSymbol]);

  async function submitLogin(event: React.FormEvent) {
    event.preventDefault();
    setError("");
    try {
      await api.login(username, password);
      setStage("totp");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Login failed");
    }
  }

  async function submitTotp(event: React.FormEvent) {
    event.preventDefault();
    setError("");
    try {
      await api.verifyTotp(totp);
      setStage("app");
    } catch (err) {
      setError(err instanceof Error ? err.message : "TOTP verification failed");
    }
  }

  async function runControl(action: "pause" | "resume" | "kill" | "close-all") {
    setError("");
    try {
      await api.control(action);
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Control command failed");
    }
  }

  async function armLive() {
    setError("");
    try {
      await api.armLive(confirmation);
      setConfirmation("");
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Live arming failed");
    }
  }

  if (stage === "password") {
    return (
      <main className="auth-shell">
        <form className="auth-card" onSubmit={submitLogin}>
          <p className="eyebrow">TradeGuard Production</p>
          <h1>Operator login</h1>
          <label>
            Username
            <input value={username} onChange={(event) => setUsername(event.target.value)} autoComplete="username" />
          </label>
          <label>
            Password
            <input
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              type="password"
              autoComplete="current-password"
            />
          </label>
          {error ? <div className="error">{error}</div> : null}
          <button type="submit">Continue</button>
        </form>
      </main>
    );
  }

  if (stage === "totp") {
    return (
      <main className="auth-shell">
        <form className="auth-card" onSubmit={submitTotp}>
          <p className="eyebrow">Second factor</p>
          <h1>Enter TOTP code</h1>
          <label>
            Authenticator code
            <input value={totp} onChange={(event) => setTotp(event.target.value)} inputMode="numeric" />
          </label>
          {error ? <div className="error">{error}</div> : null}
          <button type="submit">Verify</button>
        </form>
      </main>
    );
  }

  return (
    <main className="app-shell">
      <header className="topbar">
        <div>
          <p className="eyebrow">TradeGuard Production</p>
          <h1>Alpaca paper-first control center</h1>
        </div>
        <div className={`status status-${botState.status}`}>{botState.mode.toUpperCase()} / {botState.status.toUpperCase()}</div>
      </header>

      {error ? <div className="error wide">{error}</div> : null}

      <section className="metrics">
        <article>
          <span>Equity</span>
          <strong>{formatCurrency(portfolio.equity)}</strong>
        </article>
        <article>
          <span>Cash</span>
          <strong>{formatCurrency(portfolio.cash)}</strong>
        </article>
        <article>
          <span>Daily P/L</span>
          <strong className={portfolio.daily_pl >= 0 ? "positive" : "negative"}>{formatCurrency(portfolio.daily_pl)}</strong>
        </article>
        <article>
          <span>Open positions</span>
          <strong>{positions.length}</strong>
        </article>
      </section>

      <section className="grid">
        <div className="panel chart-panel">
          <div className="panel-heading">
            <div>
              <h2>Market monitor</h2>
              <p>SMA/RSI strategy input for {selectedSymbol}</p>
            </div>
            <select value={selectedSymbol} onChange={(event) => setSelectedSymbol(event.target.value)}>
              {["AAPL", "MSFT", "NVDA", "SPY", "QQQ"].map((symbol) => (
                <option value={symbol} key={symbol}>{symbol}</option>
              ))}
            </select>
          </div>
          <PriceChart prices={prices} />
        </div>

        <div className="panel">
          <h2>Operator controls</h2>
          <div className="button-grid">
            <button onClick={() => runControl("pause")} type="button">Pause</button>
            <button onClick={() => runControl("resume")} type="button">Resume</button>
            <button className="danger" onClick={() => runControl("kill")} type="button">Kill switch</button>
            <button className="warning" onClick={() => runControl("close-all")} type="button">Queue close all</button>
          </div>
          {botState.killed_reason ? <p className="kill-reason">{botState.killed_reason}</p> : null}

          <div className="live-arm">
            <h3>Live arming gate</h3>
            <p>Requires server-side live flag, live Alpaca credentials, TOTP session, and exact confirmation.</p>
            <input
              value={confirmation}
              onChange={(event) => setConfirmation(event.target.value)}
              placeholder="ARM LIVE TRADING"
            />
            <button className="danger" type="button" onClick={armLive}>Arm live mode</button>
          </div>
        </div>

        <div className="panel">
          <h2>Positions</h2>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Symbol</th>
                  <th>Qty</th>
                  <th>Value</th>
                  <th>Avg</th>
                </tr>
              </thead>
              <tbody>
                {positions.map((position) => (
                  <tr key={`${position.symbol}-${position.captured_at}`}>
                    <td>{position.symbol}</td>
                    <td>{position.quantity.toFixed(4)}</td>
                    <td>{formatCurrency(position.market_value)}</td>
                    <td>{formatCurrency(position.avg_entry_price)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        <div className="panel">
          <h2>Risk events</h2>
          <div className="event-list">
            {history.risk_events.map((event) => (
              <article key={`${event.event_type}-${event.created_at}`}>
                <span className={`pill ${event.severity.toLowerCase()}`}>{event.severity}</span>
                <strong>{event.event_type}</strong>
                <p>{event.message}</p>
              </article>
            ))}
          </div>
        </div>
      </section>
    </main>
  );
}
