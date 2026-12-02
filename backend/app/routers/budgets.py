from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.dependencies import get_current_user
from app.models import Budget, Category, Transaction, User
from app.schemas import BudgetCreate, BudgetResponse, BudgetUpdate

router = APIRouter(prefix="/api/budgets", tags=["budgets"])


def budget_spent(db: Session, user_id: str, budget: Budget) -> Decimal:
    transactions = db.scalars(
        select(Transaction).where(
            Transaction.user_id == user_id,
            Transaction.status == "posted",
            Transaction.transaction_date >= budget.start_date,
            Transaction.transaction_date <= budget.end_date,
        )
    ).all()
    spent = Decimal("0")
    for transaction in transactions:
        if transaction.transaction_type == "expense":
            if budget.category_id is None or transaction.category_id == budget.category_id:
                spent += transaction.amount
        elif transaction.transaction_type == "refund":
            if budget.category_id is None or transaction.category_id == budget.category_id:
                spent -= transaction.amount
    return max(spent, Decimal("0"))


def budget_response(db: Session, user_id: str, budget: Budget) -> BudgetResponse:
    spent = budget_spent(db, user_id, budget)
    remaining = budget.amount - spent
    utilisation = (spent / budget.amount * Decimal("100")).quantize(Decimal("0.01"))
    if utilisation >= 100:
        alert = "100"
    elif utilisation >= 90:
        alert = "90"
    elif utilisation >= 75:
        alert = "75"
    else:
        alert = "none"
    return BudgetResponse(
        id=budget.id,
        category_id=budget.category_id,
        period_type=budget.period_type,
        amount=budget.amount,
        start_date=budget.start_date,
        end_date=budget.end_date,
        is_active=budget.is_active,
        spent=spent,
        remaining=remaining,
        utilisation_percent=utilisation,
        alert_level=alert,
    )


@router.get("", response_model=list[BudgetResponse])
def list_budgets(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[BudgetResponse]:
    budgets = db.scalars(
        select(Budget).where(Budget.user_id == current_user.id).order_by(Budget.start_date.desc())
    ).all()
    return [budget_response(db, current_user.id, budget) for budget in budgets]


@router.post("", response_model=BudgetResponse, status_code=status.HTTP_201_CREATED)
def create_budget(
    payload: BudgetCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> BudgetResponse:
    if payload.end_date < payload.start_date:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="End date precedes start date")
    if payload.category_id:
        category = db.scalar(
            select(Category).where(Category.id == payload.category_id, Category.user_id == current_user.id)
        )
        if category is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Category not found")
        if category.category_type != "expense":
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Budget category must be an expense category")
    budget = Budget(
        user_id=current_user.id,
        category_id=payload.category_id,
        period_type=payload.period_type,
        amount=payload.amount,
        start_date=payload.start_date,
        end_date=payload.end_date,
    )
    db.add(budget)
    db.commit()
    db.refresh(budget)
    return budget_response(db, current_user.id, budget)


@router.patch("/{budget_id}", response_model=BudgetResponse)
def update_budget(
    budget_id: str,
    payload: BudgetUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> BudgetResponse:
    budget = db.scalar(select(Budget).where(Budget.id == budget_id, Budget.user_id == current_user.id))
    if budget is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Budget not found")
    if payload.amount is not None:
        budget.amount = payload.amount
    if payload.end_date is not None:
        if payload.end_date < budget.start_date:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="End date precedes start date")
        budget.end_date = payload.end_date
    if payload.is_active is not None:
        budget.is_active = payload.is_active
    db.commit()
    db.refresh(budget)
    return budget_response(db, current_user.id, budget)
