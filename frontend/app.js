/**
 * ==========================================================================
 * TRADEGUARD AI TERMINAL INTERFACE LOOP
 * ==========================================================================
 */

// --- INITIAL STATE ---
const state = {
    cash: 400.00,
    portfolioValue: 400.00,
    assetsValue: 0.00,
    currentAsset: 'SPY',
    botActive: true,
    lastUpdateTimestamp: 0,
    
    // In-memory trade markers to map on the chart
    trades: [],
    
    // Chart reference
    chartInstance: null
};

// --- CHART.JS CONFIGURATION ---
function initChart() {
    const ctx = document.getElementById('market-chart').getContext('2d');
    
    // Create glowing neon blue gradient
    const gradient = ctx.createLinearGradient(0, 0, 0, 400);
    gradient.addColorStop(0, 'rgba(56, 189, 248, 0.25)');
    gradient.addColorStop(1, 'rgba(56, 189, 248, 0.0)');

    state.chartInstance = new Chart(ctx, {
        type: 'line',
        data: {
            labels: [],
            datasets: [
                {
                    label: 'Price',
                    data: [],
                    borderColor: '#38bdf8',
                    borderWidth: 2.5,
                    backgroundColor: gradient,
                    fill: true,
                    tension: 0.2,
                    pointRadius: 0,
                    pointHoverRadius: 6,
                    pointHitRadius: 10,
                    shadowColor: 'rgba(56, 189, 248, 0.4)',
                    shadowBlur: 10
                },
                {
                    label: 'SMA(20)',
                    data: [],
                    borderColor: 'rgba(139, 92, 246, 0.45)',
                    borderWidth: 1.5,
                    borderDash: [5, 5],
                    fill: false,
                    pointRadius: 0,
                    tension: 0.1
                }
            ]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
                legend: {
                    display: false
                },
                tooltip: {
                    mode: 'index',
                    intersect: false,
                    backgroundColor: '#0d1420',
                    titleColor: '#38bdf8',
                    bodyColor: '#cbd5e1',
                    borderColor: 'rgba(56, 189, 248, 0.2)',
                    borderWidth: 1,
                    padding: 10,
                    titleFont: { family: 'Outfit', weight: 'bold' },
                    bodyFont: { family: 'Inter' }
                }
            },
            scales: {
                x: {
                    grid: {
                        color: 'rgba(56, 189, 248, 0.03)',
                        borderColor: 'transparent'
                    },
                    ticks: {
                        color: '#64748b',
                        font: { family: 'Fira Code', size: 9 },
                        maxTicksLimit: 10
                    }
                },
                y: {
                    grid: {
                        color: 'rgba(56, 189, 248, 0.05)',
                        borderColor: 'transparent'
                    },
                    ticks: {
                        color: '#64748b',
                        font: { family: 'Fira Code', size: 9 },
                        callback: function(value) {
                            return '$' + value.toLocaleString(undefined, {minimumFractionDigits: 2, maximumFractionDigits: 2});
                        }
                    }
                }
            }
        }
    });
}

function calculateSMA(prices, period) {
    if (prices.length < period) return null;
    let sum = 0;
    for (let i = prices.length - period; i < prices.length; i++) {
        sum += prices[i];
    }
    return sum / period;
}

function updateChart(prices, tradesList = []) {
    if (!state.chartInstance) return;
    
    // Compute SMA20
    const smaValues = prices.map((_, idx) => {
        return calculateSMA(prices.slice(0, idx + 1), 20);
    });
    
    state.chartInstance.data.labels = prices.map((_, idx) => `T-${prices.length - 1 - idx}`);
    state.chartInstance.data.datasets[0].data = prices;
    state.chartInstance.data.datasets[1].data = smaValues;

    // Execution Point Markers
    const pointRadii = new Array(prices.length).fill(0);
    const pointBg = new Array(prices.length).fill('#38bdf8');
    const pointBorder = new Array(prices.length).fill('transparent');
    
    tradesList.forEach(t => {
        // Find if execution matches one of our history index items (mock simple approximate lookup)
        const matchedIndex = prices.findIndex(p => Math.abs(p - t.price) < 0.05);
        if (matchedIndex !== -1) {
            pointRadii[matchedIndex] = 7;
            pointBg[matchedIndex] = t.action === 'BUY' ? '#10b981' : '#f43f5e';
            pointBorder[matchedIndex] = '#06090e';
        }
    });

    state.chartInstance.data.datasets[0].pointRadius = pointRadii;
    state.chartInstance.data.datasets[0].pointBackgroundColor = pointBg;
    state.chartInstance.data.datasets[0].pointBorderColor = pointBorder;
    state.chartInstance.data.datasets[0].pointBorderWidth = 2;
    
    state.chartInstance.update('none'); // Update without full redraw
}

// --- DOM LOGGING / TERMINAL UTILS ---
function renderTerminalFeed(decisions) {
    const term = document.getElementById('terminal-log');
    if (!term) return;
    
    if (decisions.length === 0) {
        term.innerHTML = `<div class="terminal-line system-msg">[SYSTEM] TradeGuard Decision Feed Online. Awaiting strategy triggers...</div>`;
        return;
    }
    
    // Clear & Re-render Decisions
    term.innerHTML = decisions.map(d => {
        const timeStr = d.timestamp.split(' ')[1];
        let prefix = '[SYSTEM]';
        let lineClass = 'system-msg';
        
        if (d.action === 'BUY') {
            prefix = '🟢 [BUY SIGNAL]';
            lineClass = d.approved ? 'buy-msg' : 'system-msg';
        } else if (d.action === 'SELL') {
            prefix = '🔴 [SELL SIGNAL]';
            lineClass = d.approved ? 'sell-msg' : 'system-msg';
        } else if (d.action === 'HOLD') {
            prefix = '🟡 [HOLD FILTER]';
            lineClass = 'hold-msg';
        }
        
        let output = `<span style="color: var(--color-text-dim);">${timeStr}</span> ${prefix} Symbol: <strong style="color:white;">${d.symbol}</strong> | Confidence: ${(d.confidence * 100).toFixed(0)}%<br>`;
        output += `<div class="terminal-line thought-msg">${d.reason}</div>`;
        
        if (d.approved) {
            output += `<div class="terminal-line system-msg" style="color:var(--color-success); font-family:var(--font-mono); margin-top:2px;">↳ Shield Approved: Cryptographic Certificate Issued [${d.certificate_hash}]</div>`;
        } else {
            output += `<div class="terminal-line system-msg" style="color:var(--color-danger); margin-top:2px;">↳ Shield REJECTED: ${d.rejection_reason}</div>`;
        }
        
        return `<div style="margin-bottom:12px; border-bottom:1px solid rgba(255,255,255,0.02); padding-bottom:10px;">${output}</div>`;
    }).join('');
}

function renderSafetyLogs(events) {
    const container = document.getElementById('news-container');
    if (!container) return;
    
    if (events.length === 0) {
        container.innerHTML = `
            <div class="news-item" style="text-align: center; color: var(--color-text-dim);">
                <span class="news-headline">No security violations or risk events logged.</span>
            </div>`;
        return;
    }
    
    container.innerHTML = events.map(e => {
        const timeStr = e.timestamp.split(' ')[1];
        let badgeClass = 'neutral';
        if (e.severity === 'CRITICAL') badgeClass = 'negative';
        else if (e.severity === 'WARNING') badgeClass = 'neutral';
        else if (e.severity === 'INFO') badgeClass = 'positive';
        
        return `
            <div class="news-item" style="border-left: 3px solid ${e.severity === 'CRITICAL' ? 'var(--color-danger)' : (e.severity === 'WARNING' ? 'var(--color-warning)' : 'var(--color-success)')}">
                <span class="news-time">${timeStr} | ${e.event_type}</span>
                <span class="news-headline" style="font-size:0.75rem;">${e.message}</span>
                <span class="news-impact ${badgeClass}">SECURITY LEVEL: ${e.severity}</span>
            </div>
        `;
    }).join('');
}

function renderCompletedTrades(trades) {
    const body = document.getElementById('trade-history-body');
    if (!body) return;
    
    if (trades.length === 0) {
        body.innerHTML = `
            <tr class="no-trades-row">
                <td colspan="5" style="text-align: center; color: var(--color-text-dim); padding: 2rem 0;">
                    Awaiting trade executions...
                </td>
            </tr>`;
        document.getElementById('trade-count-badge').innerText = "0 Trades";
        return;
    }
    
    document.getElementById('trade-count-badge').innerText = `${trades.length} Order${trades.length === 1 ? '' : 's'}`;
    
    body.innerHTML = trades.map(t => {
        const pnlText = t.action === 'BUY' ? '0.00' : (t.pnl >= 0 ? '+' + t.pnl.toFixed(2) : t.pnl.toFixed(2));
        const pnlClass = t.action === 'BUY' ? 'neutral' : (t.pnl >= 0 ? 'gain' : 'loss');
        
        return `
            <tr>
                <td class="ticker-cell">${t.symbol}</td>
                <td class="type-cell ${t.action.toLowerCase()}">${t.action}</td>
                <td class="price-cell">$${t.price.toLocaleString(undefined, {minimumFractionDigits: 2})}</td>
                <td class="qty-cell">${t.quantity.toFixed(3)}</td>
                <td class="pnl-cell ${pnlClass}">$${pnlText}</td>
            </tr>
        `;
    }).join('');
}

// --- SYNC INTERFACE WITH REST API ---
async function fetchUpdateLoop() {
    try {
        // 1. Fetch general portfolio balances
        const portRes = await fetch('/api/portfolio');
        const portData = await portRes.json();
        
        // Update stats
        state.cash = portData.cash;
        state.portfolioValue = portData.net_worth;
        state.assetsValue = portData.equity;
        state.botActive = portData.bot_active;
        
        document.getElementById('stat-net-worth').innerText = '$' + portData.net_worth.toLocaleString(undefined, {minimumFractionDigits: 2, maximumFractionDigits: 2});
        
        const pnlEl = document.getElementById('stat-net-pnl');
        pnlEl.className = `stat-change ${portData.total_pl >= 0 ? 'positive' : 'negative'}`;
        pnlEl.innerText = `${portData.total_pl >= 0 ? '+' : ''}${portData.total_pl.toFixed(2)}%`;
        
        document.getElementById('stat-cash').innerText = '$' + portData.cash.toLocaleString(undefined, {minimumFractionDigits: 2, maximumFractionDigits: 2});
        document.getElementById('stat-assets').innerText = '$' + portData.equity.toLocaleString(undefined, {minimumFractionDigits: 2, maximumFractionDigits: 2});
        document.getElementById('stat-strategy').innerText = portData.mode;
        
        // Update Play/Pause button visual
        const btnToggle = document.getElementById('btn-toggle-sim');
        if (state.botActive) {
            btnToggle.className = "btn btn-danger glow-button";
            btnToggle.innerHTML = "<span>⏸️ PAUSE BOT EXECUTION</span>";
            
            document.getElementById('stat-state-badge').className = "agent-state-badge indicator-glow-green";
            document.getElementById('stat-state-text').innerText = "VERIFYING";
        } else {
            btnToggle.className = "btn btn-success glow-button";
            btnToggle.innerHTML = "<span>▶️ RESUME BOT EXECUTION</span>";
            
            document.getElementById('stat-state-badge').className = "agent-state-badge indicator-glow-amber";
            document.getElementById('stat-state-text').innerText = "PAUSED";
        }
        
        // 2. Fetch active positions
        const posRes = await fetch('/api/positions');
        const posData = await posRes.json();
        
        // Find net holdings for currently selected monitor asset
        const currentPos = posData.find(p => p.symbol === state.currentAsset);
        if (currentPos) {
            document.getElementById('val-holdings').innerText = `${currentPos.quantity.toFixed(3)} Shares`;
            document.getElementById('val-avg-entry').innerText = '$' + currentPos.avg_entry_price.toLocaleString(undefined, {minimumFractionDigits: 2});
            document.getElementById('label-asset-holding').innerText = `Open Exposure (${state.currentAsset})`;
        } else {
            document.getElementById('val-holdings').innerText = "0.000 Shares";
            document.getElementById('val-avg-entry').innerText = "$0.00";
            document.getElementById('label-asset-holding').innerText = `No Active Position`;
        }
        
        // Distribution Bars
        const cashPct = state.portfolioValue > 0 ? (state.cash / state.portfolioValue) * 100 : 100;
        const assetPct = state.portfolioValue > 0 ? (state.assetsValue / state.portfolioValue) * 100 : 0;
        
        document.getElementById('bar-cash').style.width = `${cashPct}%`;
        document.getElementById('pct-cash').innerText = `${cashPct.toFixed(0)}%`;
        
        document.getElementById('bar-asset').style.width = `${assetPct}%`;
        document.getElementById('pct-asset').innerText = `${assetPct.toFixed(0)}%`;
        
        // 3. Fetch history metrics (Trades, decisions, risk logs)
        const histRes = await fetch('/api/history');
        const histData = await histRes.json();
        
        renderTerminalFeed(histData.decisions);
        renderSafetyLogs(histData.risk_events);
        renderCompletedTrades(histData.trades);
        
        // Maintain list of trade prices for chart drawing
        state.trades = histData.trades.filter(t => t.symbol === state.currentAsset);
        
        // 4. Fetch Market historical quotes for chart
        const chartRes = await fetch(`/api/market?symbol=${state.currentAsset}`);
        const chartData = await chartRes.json();
        
        // Update Chart
        document.getElementById('chart-current-price').innerText = '$' + chartData.current_price.toLocaleString(undefined, {minimumFractionDigits: 2});
        
        // Compute drift change percentages
        if (chartData.prices.length > 1) {
            const prices = chartData.prices;
            const lastPrice = prices[prices.length - 2];
            const changePct = ((prices[prices.length - 1] - lastPrice) / lastPrice) * 100;
            
            const changeEl = document.getElementById('chart-price-change');
            changeEl.className = `asset-price-change ${changePct >= 0 ? 'positive' : 'negative'}`;
            changeEl.innerText = `${changePct >= 0 ? '▲ +' : '▼ '}${changePct.toFixed(2)}%`;
            
            // Set Indicator tags
            const latestRsi = chartData.prices.length >= 15 ? "ACTIVE" : "CALCULATING";
            document.getElementById('tag-indicator-1').innerText = `RSI(14): ${latestRsi}`;
            document.getElementById('tag-indicator-2').innerText = `SMA(20): $${prices[prices.length - 1].toFixed(2)}`;
        }
        
        updateChart(chartData.prices, state.trades);
        
    } catch (e) {
        console.error("Failed to sync dashboard states with FastAPI:", e);
    }
}

// --- CONTROLS / ACTION POST DISPATCHERS ---

async function toggleBot() {
    try {
        await fetch('/api/controls/toggle', { method: 'POST' });
        await fetchUpdateLoop();
    } catch (e) {
        console.error("Failed to toggle bot:", e);
    }
}

async function emergencyCloseAll() {
    try {
        await fetch('/api/controls/close-all', { method: 'POST' });
        await fetchUpdateLoop();
    } catch (e) {
        console.error("Failed to execute emergency liquidation:", e);
    }
}

async function coldResetSystem() {
    if (confirm("Are you sure you want to completely cold reset the SQLite database? This will clear all trade logs and reset cash back to $400.00.")) {
        try {
            await fetch('/api/controls/reset', { method: 'POST' });
            // Clear chart
            if (state.chartInstance) {
                state.chartInstance.data.labels = [];
                state.chartInstance.data.datasets[0].data = [];
                state.chartInstance.data.datasets[1].data = [];
                state.chartInstance.update();
            }
            await fetchUpdateLoop();
        } catch (e) {
            console.error("Failed to clear database:", e);
        }
    }
}

// --- EVENT HANDLERS & REGISTRY ---
document.addEventListener("DOMContentLoaded", () => {
    // 1. Initialize Visual Ticker Chart
    initChart();
    
    // 2. Fetch first sync
    fetchUpdateLoop();
    
    // 3. Register Event Listeners
    
    // Monitor Asset Swap
    document.getElementById('select-asset').addEventListener("change", (e) => {
        state.currentAsset = e.target.value;
        document.getElementById('chart-asset-name').innerText = `${state.currentAsset} / USD`;
        
        // Immediate sync swap
        fetchUpdateLoop();
    });
    
    // Toggle play/pause bot
    document.getElementById('btn-toggle-sim').addEventListener("click", () => {
        toggleBot();
    });
    
    // Emergency Close all
    document.getElementById('btn-close-all').addEventListener("click", () => {
        emergencyCloseAll();
    });
    
    // Cold Database reset
    document.getElementById('btn-reset-sim').addEventListener("click", () => {
        coldResetSystem();
    });
    
    // Clear terminal console visually (re-renders next tick anyway, but nice utility)
    document.getElementById('btn-clear-term').addEventListener("click", () => {
        document.getElementById('terminal-log').innerHTML = '<div class="terminal-line system-msg">[SYSTEM] Decision logs cleared.</div>';
    });
    
    // 4. Start high-frequency dashboard synchronization loop (every 1200ms)
    setInterval(fetchUpdateLoop, 1200);
});
