from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.dependencies import get_current_user
from app.models import FinancialGoal, GoalContribution, Transaction, User
from app.schemas import (
    GoalContributionCreate,
    GoalContributionResponse,
    GoalCreate,
    GoalResponse,
    GoalUpdate,
)

router = APIRouter(prefix="/api/goals", tags=["goals"])


def goal_response(db: Session, goal: FinancialGoal) -> GoalResponse:
    contributions = db.scalars(
        select(GoalContribution).where(GoalContribution.goal_id == goal.id)
    ).all()
    contributed = sum((item.amount for item in contributions), Decimal("0"))
    progress = (contributed / goal.target_amount * Decimal("100")).quantize(Decimal("0.01"))
    return GoalResponse(
        id=goal.id,
        name=goal.name,
        target_amount=goal.target_amount,
        target_date=goal.target_date,
        status=goal.status,
        contributed=contributed,
        progress_percent=progress,
    )


@router.get("", response_model=list[GoalResponse])
def list_goals(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[GoalResponse]:
    goals = db.scalars(
        select(FinancialGoal).where(FinancialGoal.user_id == current_user.id).order_by(FinancialGoal.target_date)
    ).all()
    return [goal_response(db, goal) for goal in goals]


@router.post("", response_model=GoalResponse, status_code=status.HTTP_201_CREATED)
def create_goal(
    payload: GoalCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> GoalResponse:
    goal = FinancialGoal(
        user_id=current_user.id,
        name=payload.name,
        target_amount=payload.target_amount,
        target_date=payload.target_date,
    )
    db.add(goal)
    db.commit()
    db.refresh(goal)
    return goal_response(db, goal)


@router.patch("/{goal_id}", response_model=GoalResponse)
def update_goal(
    goal_id: str,
    payload: GoalUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> GoalResponse:
    goal = db.scalar(
        select(FinancialGoal).where(FinancialGoal.id == goal_id, FinancialGoal.user_id == current_user.id)
    )
    if goal is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Goal not found")
    if payload.name is not None:
        goal.name = payload.name
    if payload.target_amount is not None:
        goal.target_amount = payload.target_amount
    if payload.target_date is not None:
        goal.target_date = payload.target_date
    if payload.status is not None:
        goal.status = payload.status
    db.commit()
    db.refresh(goal)
    return goal_response(db, goal)


@router.post("/{goal_id}/contributions", response_model=GoalContributionResponse, status_code=status.HTTP_201_CREATED)
def add_contribution(
    goal_id: str,
    payload: GoalContributionCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> GoalContributionResponse:
    goal = db.scalar(
        select(FinancialGoal).where(FinancialGoal.id == goal_id, FinancialGoal.user_id == current_user.id)
    )
    if goal is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Goal not found")
    if payload.transaction_id:
        transaction = db.scalar(
            select(Transaction).where(
                Transaction.id == payload.transaction_id,
                Transaction.user_id == current_user.id,
            )
        )
        if transaction is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transaction not found")
        existing = db.scalar(
            select(GoalContribution).where(GoalContribution.transaction_id == transaction.id)
        )
        if existing:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Transaction already contributed to a goal")
    contribution = GoalContribution(
        goal_id=goal.id,
        amount=payload.amount,
        transaction_id=payload.transaction_id,
    )
    db.add(contribution)
    db.commit()
    db.refresh(contribution)
    return GoalContributionResponse.model_validate(contribution)
