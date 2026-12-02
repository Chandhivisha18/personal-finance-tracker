from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.dependencies import get_current_user
from app.models import NotificationSetting, User
from app.schemas import NotificationSettingsResponse, NotificationSettingsUpdate

router = APIRouter(prefix="/api/notifications", tags=["notifications"])


@router.get("/settings", response_model=NotificationSettingsResponse)
def get_settings(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    settings = db.scalar(select(NotificationSetting).where(NotificationSetting.user_id == current_user.id))
    if settings is None:
        settings = NotificationSetting(user_id=current_user.id)
        db.add(settings)
        db.commit()
        db.refresh(settings)
    return NotificationSettingsResponse.model_validate(settings)


@router.patch("/settings", response_model=NotificationSettingsResponse)
def update_settings(
    payload: NotificationSettingsUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    settings = db.scalar(select(NotificationSetting).where(NotificationSetting.user_id == current_user.id))
    if settings is None:
        settings = NotificationSetting(user_id=current_user.id)
        db.add(settings)
    for field in ("daily_summary", "budget_alerts", "recurring_reminders", "goal_reminders", "reminder_time"):
        value = getattr(payload, field)
        if value is not None:
            setattr(settings, field, value)
    db.commit()
    db.refresh(settings)
    return NotificationSettingsResponse.model_validate(settings)
