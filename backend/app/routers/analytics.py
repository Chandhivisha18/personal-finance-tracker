from datetime import date, timedelta
from decimal import Decimal
from collections import defaultdict

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.dependencies import get_current_user
from app.models import Account, Category, Transaction, User
from app.schemas import AccountSummary, AnalyticsSummary, CategoryDistribution
from app.services.finance import account_balance

router = APIRouter(prefix="/api/analytics", tags=["analytics"])


@router.get("/summary", response_model=AnalyticsSummary)
def analytics_summary(
    start_date: date | None = None,
    end_date: date | None = None,
    account_id: str | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AnalyticsSummary:
    today = date.today()
    start = start_date or today.replace(day=1)
    end = end_date or today
    if end < start:
        start, end = end, start

    query = select(Transaction).where(
        Transaction.user_id == current_user.id,
        Transaction.status == "posted",
        Transaction.transaction_date >= start,
        Transaction.transaction_date <= end,
    )
    if account_id:
        query = query.where(
            (Transaction.account_id == account_id)
            | (Transaction.destination_account_id == account_id)
        )
    transactions = db.scalars(query).all()

    income = sum((item.amount for item in transactions if item.transaction_type == "income"), Decimal("0"))
    gross_expenses = sum((item.amount for item in transactions if item.transaction_type == "expense"), Decimal("0"))
    refunds = sum((item.amount for item in transactions if item.transaction_type == "refund"), Decimal("0"))
    expenses = max(gross_expenses - refunds, Decimal("0"))
    net = income - expenses
    savings = ((income - expenses) / income * Decimal("100")).quantize(Decimal("0.01")) if income else None
    day_count = max((end - start).days + 1, 1)
    average_daily = (expenses / Decimal(day_count)).quantize(Decimal("0.01"))

    category_totals: dict[str | None, Decimal] = defaultdict(Decimal)
    monthly: dict[str, dict[str, Decimal]] = defaultdict(lambda: {"income": Decimal("0"), "expense": Decimal("0")})
    for item in transactions:
        month = item.transaction_date.strftime("%Y-%m")
        if item.transaction_type == "income":
            monthly[month]["income"] += item.amount
        elif item.transaction_type == "expense":
            monthly[month]["expense"] += item.amount
            category_totals[item.category_id] += item.amount
        elif item.transaction_type == "refund":
            monthly[month]["expense"] -= item.amount
            if item.category_id:
                category_totals[item.category_id] = max(category_totals[item.category_id] - item.amount, Decimal("0"))

    distribution: list[CategoryDistribution] = []
    for category_id, amount in sorted(category_totals.items(), key=lambda pair: pair[1], reverse=True):
        name = "Uncategorized"
        if category_id:
            category = db.get(Category, category_id)
            if category:
                name = category.name
        distribution.append(CategoryDistribution(category_id=category_id, category_name=name, amount=amount))

    account_query = select(Account).where(Account.user_id == current_user.id, Account.is_active == True)
    if account_id:
        account_query = account_query.where(Account.id == account_id)
    accounts = db.scalars(account_query).all()
    account_distribution = [
        AccountSummary(
            id=account.id,
            name=account.name,
            balance=account_balance(db, current_user.id, account.id),
        )
        for account in accounts
    ]

    monthly_trends = [
        {"month": month, "income": values["income"], "expense": values["expense"]}
        for month, values in sorted(monthly.items())
    ]

    return AnalyticsSummary(
        start_date=start,
        end_date=end,
        total_income=income,
        total_expenses=expenses,
        net_cash_flow=net,
        savings_rate=savings,
        average_daily_spending=average_daily,
        category_expenditure=distribution,
        account_distribution=account_distribution,
        monthly_trends=monthly_trends,
    )
