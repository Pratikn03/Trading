import os
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# App Directory Configurations
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(BASE_DIR, "tradeguard.db")

# Trading Rules Configuration ($400 Account Settings)
STARTING_CAPITAL = 400.00
MAX_POSITION_SIZE = 40.00   # Max total holding value in single asset
MAX_SINGLE_TRADE = 25.00    # Max value of a single trade proposal
MAX_DAILY_LOSS = 10.00      # Max loss allowed in a single day before bot auto-shutdown
MAX_DRAWDOWN = 30.00        # Max total loss from starting capital ($370 stop out)
MAX_DAILY_TRADES = 3        # Maximum number of executed trades per day
MIN_CASH_RESERVE = 100.00   # Minimum cash to retain in account

# Asset Settings
ALLOWED_ASSETS = ["SPY", "QQQ", "AAPL", "MSFT", "NVDA"]

# Alpaca Credentials (Optional, falls back to Simulated Mock Sandbox if empty)
ALPACA_API_KEY = os.getenv("ALPACA_API_KEY", "")
ALPACA_API_SECRET = os.getenv("ALPACA_API_SECRET", "")
ALPACA_PAPER = True

# Strategy Settings
DEFAULT_STRATEGY = "technical"  # "technical" or "sentiment" or "observe_only"
SIMULATION_SPEED_MS = 1500      # Speed in milliseconds of the market tick

# No Trade Zones
NO_TRADE_START_MINUTES = 10     # Minutes after open (9:30 - 9:40 AM)
NO_TRADE_END_MINUTES = 10       # Minutes before close (3:50 - 4:00 PM)
