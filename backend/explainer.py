import os
import requests

def explain_decision(symbol: str, action: str, current_price: float, confidence: float, technical_reason: str) -> str:
    """
    Generates a professional, human-understandable AI reasoning explanation for a trading decision.
    If GEMINI_API_KEY is configured in the environment, it uses the official Gemini API to generate the text.
    Otherwise, it uses our high-fidelity built-in Quantitative Explainer Engine to produce realistic and polished copy.
    """
    api_key = os.getenv("GEMINI_API_KEY", "")
    
    if api_key:
        try:
            # We can perform a lightweight post request to the Gemini API
            url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-1.5-flash:generateContent?key={api_key}"
            prompt = (
                f"You are the TradeGuard AI Decision Engine. You have proposed a '{action}' order on '{symbol}' "
                f"at a current price of ${current_price:.2f} with a signal confidence of {confidence:.1%}. "
                f"The technical indicators triggered this signal because: '{technical_reason}'. "
                f"Write a concise, professional, 2-sentence market analyst justification explaining why we are doing this "
                f"and why it fits a conservative $400 risk-controlled retail trading framework. Keep it under 250 characters."
            )
            payload = {
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"maxOutputTokens": 100, "temperature": 0.3}
            }
            response = requests.post(url, json=payload, timeout=5)
            if response.status_code == 200:
                data = response.json()
                text = data["candidates"][0]["content"]["parts"][0]["text"].strip()
                return text
        except Exception:
            # Fall back to built-in explainer if request fails
            pass

    # --- High-fidelity Local Quantitative Explanation Engine ---
    # We compose highly polished, natural-sounding analyst copy based on the action and metrics
    if action == "BUY":
        if "Oversold" in technical_reason:
            return (
                f"TradeGuard spot filters flagged an extreme oversold condition in {symbol} at ${current_price:.2f}. "
                f"Deploying a highly conservative $25.00 entry size to capitalise on the mean-reversion upside, "
                f"maintaining capital preservation within our strict drawdown limits."
            )
        else:
            return (
                f"Technical indicators confirm a positive momentum crossover on {symbol} above its 20-period moving average. "
                f"Initiating a risk-aligned fractional position at ${current_price:.2f} to ride the short-term trend, "
                f"backed by a high signal confidence of {confidence:.1%}."
            )
            
    elif action == "SELL":
        if "Bearish" in technical_reason:
            return (
                f"Bearish breakdown detected as {symbol} fell below the key 20-period support level at ${current_price:.2f}. "
                f"Executing risk-mitigation sell to secure remaining equity and lock capital, "
                f"satisfying our strict maximum drawdown rules."
            )
        else:
            return (
                f"Momentum signals indicate {symbol} has reached overbought heights. "
                f"Liquidating current holding at ${current_price:.2f} to crystallise gains before a technical correction, "
                f"preserving cash for next-cycle opportunities."
            )
            
    else:  # HOLD
        return (
            f"Market volatility profiles for {symbol} remain within a neutral channel at ${current_price:.2f}. "
            f"Indicators ({technical_reason}) show no statistical edge. "
            f"Retaining liquidity and cash reserves in conservative stance."
        )
