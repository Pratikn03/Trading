import datetime as dt
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Cookie, Depends, FastAPI, Header, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sqlalchemy import desc, select
from sqlalchemy.orm import Session, sessionmaker

from backend.production.alerts import TelegramAlertClient
from backend.production.broker import AlpacaBroker, BrokerConfig, BrokerError
from backend.production.config import Settings
from backend.production.db import create_session_factory, init_schema, session_dependency
from backend.production.models import (
    AuditEvent,
    BotState,
    Command,
    Decision,
    MarketPrice,
    PortfolioSnapshot,
    PositionSnapshot,
    RiskEvent,
    RiskProfile,
    User,
    UserSession,
    utc_now,
)
from backend.production.risk import RiskConfig
from backend.production.security import (
    create_user_session,
    csrf_matches,
    load_session,
    rotate_csrf,
    verify_password,
    verify_totp,
)


class LoginRequest(BaseModel):
    username: str
    password: str


class TotpRequest(BaseModel):
    code: str


class LiveArmRequest(BaseModel):
    confirmation: str


def get_or_create_bot_state(session: Session) -> BotState:
    bot_state = session.get(BotState, 1)
    if bot_state is None:
        bot_state = BotState(id=1, status="paused", mode="paper")
        session.add(bot_state)
        session.flush()
    return bot_state


def ensure_default_risk_profile(session: Session) -> None:
    existing = session.scalar(select(RiskProfile).where(RiskProfile.name == "current-equivalent"))
    if existing:
        return
    config = RiskConfig.current_equivalent()
    session.add(
        RiskProfile(
            name="current-equivalent",
            max_order_pct=config.max_order_pct,
            max_position_pct=config.max_position_pct,
            max_daily_loss_pct=config.max_daily_loss_pct,
            max_drawdown_pct=config.max_drawdown_pct,
            min_cash_reserve_pct=config.min_cash_reserve_pct,
            max_daily_trades=config.max_daily_trades,
            is_active=True,
        )
    )


def audit(session: Session, action: str, request: Request, user_id: int | None = None, detail: str = "") -> None:
    session.add(
        AuditEvent(
            actor_user_id=user_id,
            action=action,
            ip_address=request.client.host if request.client else None,
            detail=detail,
        )
    )


def create_app(
    settings: Settings | None = None,
    session_factory: sessionmaker[Session] | None = None,
    broker: AlpacaBroker | None = None,
    alert_client: TelegramAlertClient | None = None,
) -> FastAPI:
    settings = settings or Settings.from_env()
    session_factory = session_factory or create_session_factory(settings)
    init_schema(session_factory)
    broker = broker or AlpacaBroker(
        BrokerConfig(
            mode=settings.alpaca_mode,
            paper_api_key=settings.alpaca_paper_api_key,
            paper_api_secret=settings.alpaca_paper_api_secret,
            live_api_key=settings.alpaca_live_api_key,
            live_api_secret=settings.alpaca_live_api_secret,
        )
    )
    alert_client = alert_client or TelegramAlertClient(settings.telegram_bot_token, settings.telegram_chat_id)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        with session_factory() as session:
            get_or_create_bot_state(session)
            ensure_default_risk_profile(session)
            session.commit()
        yield

    app = FastAPI(title="TradeGuard Production API", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.allowed_origins),
        allow_credentials=True,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type", "X-CSRF-Token"],
    )

    get_db = session_dependency(session_factory)

    def require_session(
        request: Request,
        session: Annotated[Session, Depends(get_db)],
        response: Response,
        token: Annotated[str | None, Cookie(alias=settings.session_cookie_name)] = None,
        csrf_token: Annotated[str | None, Header(alias="X-CSRF-Token")] = None,
        require_totp: bool = True,
        require_csrf: bool = True,
    ) -> UserSession:
        auth_session = load_session(session, token)
        if not auth_session:
            raise HTTPException(status_code=401, detail="Authentication required")
        if require_totp and not auth_session.totp_verified:
            raise HTTPException(status_code=403, detail="TOTP verification required")
        if require_csrf and not csrf_matches(auth_session, csrf_token):
            raise HTTPException(status_code=403, detail="Invalid CSRF token")
        response.headers["X-CSRF-Token"] = csrf_token or ""
        return auth_session

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/api/auth/login")
    def login(payload: LoginRequest, request: Request, response: Response, session: Annotated[Session, Depends(get_db)]):
        user = session.scalar(select(User).where(User.username == payload.username))
        if not user or not user.is_active or not verify_password(payload.password, user.password_hash):
            audit(session, "auth.login_failed", request, detail=payload.username)
            session.commit()
            raise HTTPException(status_code=401, detail="Invalid credentials")

        raw_token, csrf_token, _auth_session = create_user_session(session, user)
        user.failed_login_count = 0
        audit(session, "auth.login_password_ok", request, user_id=user.id)
        session.commit()
        response.set_cookie(
            settings.session_cookie_name,
            raw_token,
            httponly=True,
            secure=settings.secure_cookies,
            samesite="strict",
            max_age=12 * 60 * 60,
        )
        response.headers["X-CSRF-Token"] = csrf_token
        return {"totp_required": True}

    @app.post("/api/auth/totp/verify")
    def verify_totp_endpoint(
        payload: TotpRequest,
        request: Request,
        response: Response,
        session: Annotated[Session, Depends(get_db)],
        token: Annotated[str | None, Cookie(alias=settings.session_cookie_name)] = None,
        csrf_token: Annotated[str | None, Header(alias="X-CSRF-Token")] = None,
    ):
        auth_session = load_session(session, token)
        if not auth_session:
            raise HTTPException(status_code=401, detail="Authentication required")
        if not csrf_matches(auth_session, csrf_token):
            raise HTTPException(status_code=403, detail="Invalid CSRF token")
        user = session.get(User, auth_session.user_id)
        if not user or not verify_totp(user.totp_secret, payload.code):
            audit(session, "auth.totp_failed", request, user_id=auth_session.user_id)
            session.commit()
            raise HTTPException(status_code=403, detail="Invalid TOTP code")

        auth_session.totp_verified = True
        new_csrf = rotate_csrf(session, auth_session)
        audit(session, "auth.totp_verified", request, user_id=auth_session.user_id)
        session.commit()
        response.headers["X-CSRF-Token"] = new_csrf
        return {"authenticated": True}

    @app.post("/api/auth/logout")
    def logout(
        request: Request,
        response: Response,
        session: Annotated[Session, Depends(get_db)],
        auth_session: Annotated[UserSession, Depends(require_session)],
    ):
        auth_session.revoked_at = utc_now()
        audit(session, "auth.logout", request, user_id=auth_session.user_id)
        session.commit()
        response.delete_cookie(settings.session_cookie_name)
        return {"success": True}

    @app.get("/api/me")
    def me(session: Annotated[Session, Depends(get_db)], auth_session: Annotated[UserSession, Depends(require_session)]):
        user = session.get(User, auth_session.user_id)
        return {"username": user.username if user else "", "totp_verified": auth_session.totp_verified}

    def operator_dependency(
        request: Request,
        response: Response,
        session: Annotated[Session, Depends(get_db)],
        token: Annotated[str | None, Cookie(alias=settings.session_cookie_name)] = None,
        csrf_token: Annotated[str | None, Header(alias="X-CSRF-Token")] = None,
    ) -> UserSession:
        return require_session(request, session, response, token, csrf_token, require_totp=True, require_csrf=True)

    @app.get("/api/bot-state")
    def bot_state(session: Annotated[Session, Depends(get_db)]):
        state = get_or_create_bot_state(session)
        return {"status": state.status, "mode": state.mode, "killed_reason": state.killed_reason}

    @app.post("/api/controls/pause")
    def pause(
        request: Request,
        session: Annotated[Session, Depends(get_db)],
        auth_session: Annotated[UserSession, Depends(operator_dependency)],
    ):
        state = get_or_create_bot_state(session)
        state.status = "paused"
        session.add(Command(command_type="pause", status="pending", created_by_user_id=auth_session.user_id))
        audit(session, "controls.pause", request, user_id=auth_session.user_id)
        session.commit()
        return {"status": state.status}

    @app.post("/api/controls/resume")
    def resume(
        request: Request,
        session: Annotated[Session, Depends(get_db)],
        auth_session: Annotated[UserSession, Depends(operator_dependency)],
    ):
        state = get_or_create_bot_state(session)
        if state.status == "killed":
            raise HTTPException(status_code=409, detail="Bot is killed and must be explicitly cleared before resume")
        state.status = "running"
        session.add(Command(command_type="resume", status="pending", created_by_user_id=auth_session.user_id))
        audit(session, "controls.resume", request, user_id=auth_session.user_id)
        session.commit()
        return {"status": state.status}

    @app.post("/api/controls/kill")
    def kill(
        request: Request,
        session: Annotated[Session, Depends(get_db)],
        auth_session: Annotated[UserSession, Depends(operator_dependency)],
    ):
        state = get_or_create_bot_state(session)
        state.status = "killed"
        state.killed_reason = "Manual operator kill switch"
        session.add(Command(command_type="kill", status="pending", created_by_user_id=auth_session.user_id))
        session.add(RiskEvent(event_type="MANUAL_KILL", message=state.killed_reason, severity="CRITICAL"))
        audit(session, "controls.kill", request, user_id=auth_session.user_id)
        session.commit()
        alert_client.send("TradeGuard kill switch activated manually.")
        return {"status": state.status}

    @app.post("/api/controls/close-all")
    def close_all(
        request: Request,
        session: Annotated[Session, Depends(get_db)],
        auth_session: Annotated[UserSession, Depends(operator_dependency)],
    ):
        session.add(Command(command_type="close_all", status="pending", created_by_user_id=auth_session.user_id))
        audit(session, "controls.close_all", request, user_id=auth_session.user_id)
        session.commit()
        return {"queued": True}

    @app.post("/api/live/arm")
    def arm_live(
        payload: LiveArmRequest,
        request: Request,
        session: Annotated[Session, Depends(get_db)],
        auth_session: Annotated[UserSession, Depends(operator_dependency)],
    ):
        if not settings.live_trading_enabled:
            raise HTTPException(status_code=403, detail="LIVE_TRADING_ENABLED must be true before live arming")
        if payload.confirmation != "ARM LIVE TRADING":
            raise HTTPException(status_code=400, detail="Confirmation phrase mismatch")
        try:
            broker.assert_ready()
        except BrokerError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

        state = get_or_create_bot_state(session)
        state.mode = "live"
        state.status = "paused"
        state.live_armed_at = dt.datetime.now(dt.timezone.utc)
        audit(session, "live.arm", request, user_id=auth_session.user_id)
        session.commit()
        alert_client.send("TradeGuard live mode armed. Bot remains paused.")
        return {"mode": state.mode, "status": state.status}

    @app.get("/api/portfolio")
    def portfolio(session: Annotated[Session, Depends(get_db)]):
        snapshot = session.scalar(select(PortfolioSnapshot).order_by(desc(PortfolioSnapshot.captured_at)))
        if not snapshot:
            return {"equity": 0.0, "cash": 0.0, "daily_pl": 0.0}
        return {"equity": snapshot.equity, "cash": snapshot.cash, "daily_pl": snapshot.daily_pl}

    @app.get("/api/positions")
    def positions(session: Annotated[Session, Depends(get_db)]):
        rows = session.scalars(select(PositionSnapshot).order_by(desc(PositionSnapshot.captured_at)).limit(50)).all()
        return [
            {
                "symbol": row.symbol,
                "quantity": row.quantity,
                "market_value": row.market_value,
                "avg_entry_price": row.avg_entry_price,
                "captured_at": row.captured_at.isoformat(),
            }
            for row in rows
        ]

    @app.get("/api/history")
    def history(session: Annotated[Session, Depends(get_db)]):
        decisions = session.scalars(select(Decision).order_by(desc(Decision.created_at)).limit(40)).all()
        risks = session.scalars(select(RiskEvent).order_by(desc(RiskEvent.created_at)).limit(40)).all()
        return {
            "decisions": [
                {
                    "symbol": d.symbol,
                    "action": d.action,
                    "confidence": d.confidence,
                    "reason": d.reason,
                    "approved": d.approved,
                    "rejection_reason": d.rejection_reason,
                    "created_at": d.created_at.isoformat(),
                }
                for d in decisions
            ],
            "risk_events": [
                {
                    "event_type": event.event_type,
                    "message": event.message,
                    "severity": event.severity,
                    "created_at": event.created_at.isoformat(),
                }
                for event in risks
            ],
        }

    @app.get("/api/market")
    def market(symbol: str, session: Annotated[Session, Depends(get_db)]):
        prices = session.scalars(
            select(MarketPrice).where(MarketPrice.symbol == symbol).order_by(desc(MarketPrice.captured_at)).limit(100)
        ).all()
        prices = list(reversed(prices))
        return {"symbol": symbol, "prices": [row.price for row in prices]}

    return app
