from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class RefreshRequest(BaseModel):
    refresh_token: str


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    email: str
    is_active: bool


class AccountCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    account_type: str = Field(pattern="^(cash|bank|wallet|credit_card|investment|other)$")
    opening_balance: Decimal = Field(default=Decimal("0.00"), ge=-999999999999.99, le=999999999999.99)


class AccountUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    account_type: str | None = Field(default=None, pattern="^(cash|bank|wallet|credit_card|investment|other)$")
    is_active: bool | None = None


class AccountResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    account_type: str
    opening_balance: Decimal
    is_active: bool
    balance: Decimal = Decimal("0.00")


class TransactionCreate(BaseModel):
    transaction_type: str = Field(pattern="^(income|expense|transfer|refund|reversal)$")
    amount: Decimal = Field(gt=0, le=999999999999.99)
    transaction_date: date
    account_id: str | None = None
    destination_account_id: str | None = None
    category_id: str | None = None
    description: str | None = Field(default=None, max_length=255)
    payment_method: str | None = Field(default=None, max_length=50)
    notes: str | None = None
    idempotency_key: str | None = Field(default=None, max_length=100)


class TransferCreate(BaseModel):
    source_account_id: str
    destination_account_id: str
    amount: Decimal = Field(gt=0, le=999999999999.99)
    transaction_date: date
    description: str | None = Field(default=None, max_length=255)
    idempotency_key: str | None = Field(default=None, max_length=100)


class TransactionUpdate(BaseModel):
    description: str | None = Field(default=None, max_length=255)
    payment_method: str | None = Field(default=None, max_length=50)
    notes: str | None = None
    category_id: str | None = None


class RefundCreate(BaseModel):
    amount: Decimal = Field(gt=0, le=999999999999.99)
    transaction_date: date
    description: str | None = Field(default=None, max_length=255)
    idempotency_key: str | None = Field(default=None, max_length=100)


class LedgerEntryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    account_id: str
    entry_type: str
    amount: Decimal
    created_at: datetime


class TransactionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    transaction_type: str
    account_id: str | None
    destination_account_id: str | None
    original_transaction_id: str | None
    category_id: str | None
    amount: Decimal
    description: str | None
    transaction_date: date
    payment_method: str | None
    notes: str | None
    status: str
    idempotency_key: str | None
    version: int


class CategoryCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    category_type: str = Field(pattern="^(income|expense)$")
    parent_id: str | None = None
    icon: str | None = Field(default=None, max_length=100)


class CategoryUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    parent_id: str | None = None
    icon: str | None = Field(default=None, max_length=100)
    is_active: bool | None = None


class CategoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    category_type: str
    parent_id: str | None
    icon: str | None
    is_active: bool


class CategoryDistribution(BaseModel):
    category_id: str | None
    category_name: str
    amount: Decimal


class AccountSummary(BaseModel):
    id: str
    name: str
    balance: Decimal


class DashboardSummary(BaseModel):
    total_income: Decimal
    total_expenses: Decimal
    net_cash_flow: Decimal
    available_balance: Decimal
    savings_rate: Decimal | None
    recent_transactions: list[TransactionResponse]
    category_expenditure: list[CategoryDistribution]
    account_balances: list[AccountSummary]


class BudgetCreate(BaseModel):
    category_id: str | None = None
    period_type: str = Field(pattern="^(weekly|monthly)$")
    amount: Decimal = Field(gt=0, le=999999999999.99)
    start_date: date
    end_date: date


class BudgetUpdate(BaseModel):
    amount: Decimal | None = Field(default=None, gt=0, le=999999999999.99)
    end_date: date | None = None
    is_active: bool | None = None


class BudgetResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    category_id: str | None
    period_type: str
    amount: Decimal
    start_date: date
    end_date: date
    is_active: bool
    spent: Decimal = Decimal("0")
    remaining: Decimal = Decimal("0")
    utilisation_percent: Decimal = Decimal("0")
    alert_level: str = "none"


class RecurringCreate(BaseModel):
    transaction_type: str = Field(pattern="^(income|expense|transfer)$")
    amount: Decimal = Field(gt=0, le=999999999999.99)
    category_id: str | None = None
    account_id: str
    destination_account_id: str | None = None
    frequency: str = Field(pattern="^(daily|weekly|monthly|yearly|custom)$")
    interval: int = Field(default=1, ge=1, le=365)
    start_date: date
    end_date: date | None = None
    description: str | None = Field(default=None, max_length=255)
    idempotency_key: str | None = Field(default=None, max_length=100)


class RecurringUpdate(BaseModel):
    amount: Decimal | None = Field(default=None, gt=0, le=999999999999.99)
    end_date: date | None = None
    status: str | None = Field(default=None, pattern="^(active|paused|cancelled)$")
    description: str | None = Field(default=None, max_length=255)


class RecurringResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    transaction_type: str
    amount: Decimal
    category_id: str | None
    account_id: str
    destination_account_id: str | None
    frequency: str
    interval: int
    start_date: date
    end_date: date | None
    next_run_at: date
    description: str | None
    status: str


class RecurringOccurrenceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    recurring_rule_id: str
    scheduled_at: date
    transaction_id: str | None
    status: str


class GoalCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    target_amount: Decimal = Field(gt=0, le=999999999999.99)
    target_date: date


class GoalUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    target_amount: Decimal | None = Field(default=None, gt=0, le=999999999999.99)
    target_date: date | None = None
    status: str | None = Field(default=None, pattern="^(active|completed|cancelled)$")


class GoalContributionCreate(BaseModel):
    amount: Decimal = Field(gt=0, le=999999999999.99)
    transaction_id: str | None = None


class GoalContributionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    goal_id: str
    amount: Decimal
    transaction_id: str | None
    created_at: datetime


class GoalResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    target_amount: Decimal
    target_date: date
    status: str
    contributed: Decimal = Decimal("0")
    progress_percent: Decimal = Decimal("0")


class AnalyticsSummary(BaseModel):
    start_date: date
    end_date: date
    total_income: Decimal
    total_expenses: Decimal
    net_cash_flow: Decimal
    savings_rate: Decimal | None
    average_daily_spending: Decimal
    category_expenditure: list[CategoryDistribution]
    account_distribution: list[AccountSummary]
    monthly_trends: list[dict]


class ReportExportRequest(BaseModel):
    report_type: str = Field(pattern="^(income|expense|category|account|budget|savings)$")
    format: str = Field(pattern="^(xlsx|pdf)$")
    start_date: date | None = None
    end_date: date | None = None


class AIChatRequest(BaseModel):
    conversation_id: str | None = None
    message: str = Field(min_length=1, max_length=4000)


class AIConversationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    title: str
    created_at: datetime
    updated_at: datetime


class AIMessageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    conversation_id: str
    role: str
    content: str
    created_at: datetime


class SyncPushRequest(BaseModel):
    operation_id: str = Field(min_length=1, max_length=100)
    entity_type: str = Field(pattern="^(transaction|account|category|budget|goal)$")
    entity_id: str | None = None
    operation_type: str = Field(pattern="^(create|update|void)$")
    payload: dict
    version: int = Field(default=1, ge=1)


class SyncPullItem(BaseModel):
    id: str
    entity_type: str
    entity_id: str
    updated_at: datetime
    payload: dict


class NotificationSettingsUpdate(BaseModel):
    daily_summary: bool | None = None
    budget_alerts: bool | None = None
    recurring_reminders: bool | None = None
    goal_reminders: bool | None = None
    reminder_time: str | None = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")


class NotificationSettingsResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    daily_summary: bool
    budget_alerts: bool
    recurring_reminders: bool
    goal_reminders: bool
    reminder_time: str
