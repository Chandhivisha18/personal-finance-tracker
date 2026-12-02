from datetime import date, timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.dependencies import get_current_user
from app.models import Account, Category, Transaction, User
from app.schemas import (
    AccountSummary,
    CategoryDistribution,
    DashboardSummary,
    TransactionResponse,
)
from app.services.finance import account_balance

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


@router.get("/summary", response_model=DashboardSummary)
def dashboard_summary(
    period: str = Query(default="month", pattern="^(day|week|month|custom)$"),
    start_date: date | None = None,
    end_date: date | None = None,
    account_id: str | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DashboardSummary:
    today = date.today()
    if period == "day":
        start, end = today, today
    elif period == "week":
        start, end = today - timedelta(days=today.weekday()), today
    elif period == "custom":
        start, end = start_date or today.replace(day=1), end_date or today
    else:
        start, end = today.replace(day=1), today

    account_query = select(Account).where(Account.user_id == current_user.id, Account.is_active == True)
    if account_id:
        account_query = account_query.where(Account.id == account_id)
    accounts = db.scalars(account_query).all()
    account_ids = [account.id for account in accounts]

    transaction_query = select(Transaction).where(
        Transaction.user_id == current_user.id,
        Transaction.status == "posted",
        Transaction.transaction_date >= start,
        Transaction.transaction_date <= end,
    )
    if account_ids:
        transaction_query = transaction_query.where(
            (Transaction.account_id.in_(account_ids))
            | (Transaction.destination_account_id.in_(account_ids))
        )
    transactions = db.scalars(transaction_query).all()

    income = sum(
        (transaction.amount for transaction in transactions if transaction.transaction_type == "income"),
        Decimal("0"),
    )
    gross_expenses = sum(
        (transaction.amount for transaction in transactions if transaction.transaction_type == "expense"),
        Decimal("0"),
    )
    refunds = sum(
        (transaction.amount for transaction in transactions if transaction.transaction_type == "refund"),
        Decimal("0"),
    )
    expenses = max(gross_expenses - refunds, Decimal("0"))
    net_cash_flow = income - expenses
    available_balance = sum(
        (account_balance(db, current_user.id, account.id) for account in accounts),
        Decimal("0"),
    )
    savings_rate = ((income - expenses) / income * Decimal("100")).quantize(Decimal("0.01")) if income else None

    category_totals: dict[str | None, Decimal] = {}
    for transaction in transactions:
        if transaction.transaction_type == "expense":
            category_totals[transaction.category_id] = (
                category_totals.get(transaction.category_id, Decimal("0")) + transaction.amount
            )
    for transaction in transactions:
        if transaction.transaction_type == "refund" and transaction.category_id:
            category_totals[transaction.category_id] = max(
                category_totals.get(transaction.category_id, Decimal("0")) - transaction.amount,
                Decimal("0"),
            )

    distribution: list[CategoryDistribution] = []
    for category_id, amount in sorted(category_totals.items(), key=lambda item: item[1], reverse=True):
        category_name = "Uncategorized"
        if category_id:
            category = db.get(Category, category_id)
            if category and category.user_id == current_user.id:
                category_name = category.name
        distribution.append(CategoryDistribution(category_id=category_id, category_name=category_name, amount=amount))

    recent = db.scalars(
        select(Transaction)
        .where(Transaction.user_id == current_user.id)
        .order_by(Transaction.transaction_date.desc(), Transaction.created_at.desc())
        .limit(10)
    ).all()

    return DashboardSummary(
        total_income=income,
        total_expenses=expenses,
        net_cash_flow=net_cash_flow,
        available_balance=available_balance,
        savings_rate=savings_rate,
        recent_transactions=[TransactionResponse.model_validate(transaction) for transaction in recent],
        category_expenditure=distribution,
        account_balances=[
            AccountSummary(
                id=account.id,
                name=account.name,
                balance=account_balance(db, current_user.id, account.id),
            )
            for account in accounts
        ],
    )
