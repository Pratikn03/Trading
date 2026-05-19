from typing import List, Optional, Dict, Tuple

# Keep an in-memory buffer of recent stock prices (up to 50 ticks)
PRICE_HISTORY_BUFFERS: Dict[str, List[float]] = {}

def update_price_history(symbol: str, current_price: float) -> List[float]:
    """
    Append the current price to the in-memory window buffer and cap it at 50 ticks.
    """
    if symbol not in PRICE_HISTORY_BUFFERS:
        # Pre-populate history buffer with slightly deviated historical mock prices
        # so that technical indicators (RSI/SMA) calculate immediately on startup!
        PRICE_HISTORY_BUFFERS[symbol] = [
            round(current_price * (0.95 + (i * 0.001)), 2) for i in range(25)
        ]
        
    buffer = PRICE_HISTORY_BUFFERS[symbol]
    buffer.append(current_price)
    
    # Cap history buffer to 50 data points
    if len(buffer) > 50:
        buffer.pop(0)
        
    return buffer

def calculate_sma(prices: List[float], period: int) -> Optional[float]:
    if len(prices) < period:
        return None
    return round(sum(prices[-period:]) / period, 2)

def calculate_rsi(prices: List[float], period: int = 14) -> float:
    if len(prices) <= period:
        return 50.0  # Default neutral
        
    gains = 0.0
    losses = 0.0
    
    for i in range(len(prices) - period, len(prices)):
        diff = prices[i] - prices[i - 1]
        if diff > 0:
            gains += diff
        else:
            losses -= diff
            
    if losses == 0:
        return 100.0
        
    rs = gains / losses
    return round(100.0 - (100.0 / (1.0 + rs)), 1)

def evaluate_signals(symbol: str, prices: List[float], quantity_held: float) -> Tuple[str, float, float, str]:
    """
    Evaluates SMA and RSI criteria to determine signals.
    Returns: (action, amount_usd, confidence, reason)
    - action: BUY, SELL, or HOLD
    - amount_usd: proposed size (BUY proposal uses $25 per rule)
    - confidence: 0.0 to 1.0 indicator of signal strength
    - reason: concise technical rationale
    """
    current_price = prices[-1]
    sma20 = calculate_sma(prices, 20)
    rsi14 = calculate_rsi(prices, 14)
    
    if not sma20:
        return "HOLD", 0.0, 0.5, "Warmup phase: collecting price window data."
        
    # Proposed BUY size is strict $25.00 under $400 account guidelines
    proposed_size = 25.00
    
    # Strategy Logic
    if quantity_held == 0:
        # BUY Triggers:
        # 1. Gold cross (Price > SMA20) and RSI is not overbought (RSI < 48)
        if current_price > sma20 and rsi14 < 48:
            confidence = min(0.9, 0.5 + (48 - rsi14) / 100.0)
            return "BUY", proposed_size, round(confidence, 2), f"Golden crossover (Price ${current_price:.2f} > SMA20 ${sma20:.2f}) & constructive RSI ({rsi14})."
            
        # 2. Extreme oversold condition (RSI < 30)
        elif rsi14 < 30:
            confidence = min(0.95, 0.7 + (30 - rsi14) / 50.0)
            return "BUY", proposed_size, round(confidence, 2), f"Oversold correction detected (RSI {rsi14} < 30). Submitting contrarian purchase."
            
        else:
            return "HOLD", 0.0, 0.5, f"Indicators neutral (RSI {rsi14}, Spot ${current_price:.2f} near SMA20 ${sma20:.2f}). Holding liquidity."
            
    else:
        # SELL Triggers (Liquidate position):
        # 1. Price slips below SMA20 (Bearish breakdown)
        if current_price < sma20:
            return "SELL", 0.0, 0.85, f"Bearish crossover (Spot ${current_price:.2f} < SMA20 ${sma20:.2f}). Securing remaining equity."
            
        # 2. Overbought conditions (RSI > 70)
        elif rsi14 > 70:
            return "SELL", 0.0, 0.90, f"Overbought warning (RSI {rsi14} > 70). Taking profits at momentum high."
            
        else:
            return "HOLD", 0.0, 0.5, f"Trend remains positive (RSI {rsi14}, Spot ${current_price:.2f} above SMA20 ${sma20:.2f}). Maintaining exposure."
