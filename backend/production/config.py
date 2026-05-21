import os
from dataclasses import dataclass, field


def _env_bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _env_tuple(name: str, default: tuple[str, ...]) -> tuple[str, ...]:
    raw = os.getenv(name)
    if not raw:
        return default
    return tuple(part.strip() for part in raw.split(",") if part.strip())


@dataclass(frozen=True)
class Settings:
    database_url: str = "sqlite:///./tradeguard-production.db"
    environment: str = "development"
    allowed_origins: tuple[str, ...] = field(default_factory=lambda: ("https://localhost",))
    session_cookie_name: str = "tradeguard_session"
    secure_cookies: bool = True
    live_trading_enabled: bool = False
    alpaca_mode: str = "paper"
    alpaca_paper_api_key: str = ""
    alpaca_paper_api_secret: str = ""
    alpaca_live_api_key: str = ""
    alpaca_live_api_secret: str = ""
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            database_url=os.getenv("DATABASE_URL", "sqlite:///./tradeguard-production.db"),
            environment=os.getenv("APP_ENV", "development"),
            allowed_origins=_env_tuple("ALLOWED_ORIGINS", ("https://localhost",)),
            secure_cookies=_env_bool("SECURE_COOKIES", True),
            live_trading_enabled=_env_bool("LIVE_TRADING_ENABLED", False),
            alpaca_mode=os.getenv("ALPACA_MODE", "paper"),
            alpaca_paper_api_key=os.getenv("ALPACA_PAPER_API_KEY", ""),
            alpaca_paper_api_secret=os.getenv("ALPACA_PAPER_API_SECRET", ""),
            alpaca_live_api_key=os.getenv("ALPACA_LIVE_API_KEY", ""),
            alpaca_live_api_secret=os.getenv("ALPACA_LIVE_API_SECRET", ""),
            telegram_bot_token=os.getenv("TELEGRAM_BOT_TOKEN", ""),
            telegram_chat_id=os.getenv("TELEGRAM_CHAT_ID", ""),
        )
