from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import Base, engine, get_db
from app.dependencies import get_current_user
from app.models import User
from app.schemas import LoginRequest, RefreshRequest, TokenResponse, UserResponse
from app.security import create_access_token, create_refresh_token, decode_token, verify_password
from app.routers.accounts import router as accounts_router, transfer_router
from app.routers.categories import router as categories_router
from app.routers.dashboard import router as dashboard_router
from app.routers.budgets import router as budgets_router
from app.routers.recurring import router as recurring_router
from app.routers.goals import router as goals_router
from app.routers.analytics import router as analytics_router
from app.routers.reports import router as reports_router
from app.routers.ai import router as ai_router
from app.routers.sync import router as sync_router
from app.routers.backups import router as backups_router
from app.routers.notifications import router as notifications_router
from app.routers.transactions import router as transactions_router

settings = get_settings()


@asynccontextmanager
async def lifespan(_: FastAPI):
    Base.metadata.create_all(bind=engine)
    yield


app = FastAPI(title="Personal Finance Tracker API", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(accounts_router)
app.include_router(transfer_router)
app.include_router(transactions_router)
app.include_router(categories_router)
app.include_router(dashboard_router)
app.include_router(budgets_router)
app.include_router(recurring_router)
app.include_router(goals_router)
app.include_router(analytics_router)
app.include_router(reports_router)
app.include_router(ai_router)
app.include_router(sync_router)
app.include_router(backups_router)
app.include_router(notifications_router)

@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/api/auth/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    user = db.scalar(select(User).where(User.email == payload.email.lower()))
    if user is None or not user.is_active or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")
    return TokenResponse(
        access_token=create_access_token(user.id),
        refresh_token=create_refresh_token(user.id),
    )


@app.post("/api/auth/refresh", response_model=TokenResponse)
def refresh(payload: RefreshRequest, db: Session = Depends(get_db)) -> TokenResponse:
    try:
        user_id = decode_token(payload.refresh_token, "refresh")
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc
    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Inactive or unknown user")
    return TokenResponse(
        access_token=create_access_token(user.id),
        refresh_token=create_refresh_token(user.id),
    )


@app.get("/api/auth/me", response_model=UserResponse)
def me(current_user: User = Depends(get_current_user)) -> User:
    return current_user
