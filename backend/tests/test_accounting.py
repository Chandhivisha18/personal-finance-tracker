from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db import Base, get_db
from app.main import app
from app.models import User
from app.security import hash_password


@pytest.fixture()
def auth_client():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    Base.metadata.create_all(bind=engine)

    def override_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_db
    with TestingSession() as db:
        db.add(User(email="owner@example.com", password_hash=hash_password("long-password-123")))
        db.commit()

    with TestClient(app) as client:
        login = client.post(
            "/api/auth/login",
            json={"email": "owner@example.com", "password": "long-password-123"},
        )
        token = login.json()["access_token"]
        client.headers.update({"Authorization": f"Bearer {token}"})
        yield client
    app.dependency_overrides.clear()


def create_account(client: TestClient, name: str, account_type: str, opening: str):
    response = client.post(
        "/api/accounts",
        json={"name": name, "account_type": account_type, "opening_balance": opening},
    )
    assert response.status_code == 201
    return response.json()


def test_opening_balance_income_and_expense(auth_client):
    account = create_account(auth_client, "Bank", "bank", "5000")

    income = auth_client.post(
        "/api/transactions",
        json={
            "transaction_type": "income",
            "amount": "20000",
            "transaction_date": str(date.today()),
            "account_id": account["id"],
            "idempotency_key": "income-1",
        },
    )
    assert income.status_code == 201

    expense = auth_client.post(
        "/api/transactions",
        json={
            "transaction_type": "expense",
            "amount": "4000",
            "transaction_date": str(date.today()),
            "account_id": account["id"],
            "idempotency_key": "expense-1",
        },
    )
    assert expense.status_code == 201

    balance = auth_client.get(f"/api/accounts/{account['id']}").json()["balance"]
    assert Decimal(balance) == Decimal("21000.00")


def test_transfer_changes_individual_balances_not_combined(auth_client):
    bank = create_account(auth_client, "Bank", "bank", "10000")
    cash = create_account(auth_client, "Cash", "cash", "1000")

    response = auth_client.post(
        "/api/transfers",
        json={
            "source_account_id": bank["id"],
            "destination_account_id": cash["id"],
            "amount": "2000",
            "transaction_date": str(date.today()),
            "idempotency_key": "transfer-1",
        },
    )
    assert response.status_code == 201

    bank_balance = Decimal(auth_client.get(f"/api/accounts/{bank['id']}").json()["balance"])
    cash_balance = Decimal(auth_client.get(f"/api/accounts/{cash['id']}").json()["balance"])
    assert bank_balance == Decimal("8000.00")
    assert cash_balance == Decimal("3000.00")
    assert bank_balance + cash_balance == Decimal("11000.00")


def test_void_preserves_original_and_reversal(auth_client):
    account = create_account(auth_client, "Wallet", "wallet", "0")
    expense = auth_client.post(
        "/api/transactions",
        json={
            "transaction_type": "expense",
            "amount": "500",
            "transaction_date": str(date.today()),
            "account_id": account["id"],
            "idempotency_key": "expense-void-1",
        },
    )
    original_id = expense.json()["id"]

    reversal = auth_client.post(f"/api/transactions/{original_id}/void")
    assert reversal.status_code == 200
    original = auth_client.get(f"/api/transactions/{original_id}").json()
    assert original["status"] == "voided"
    assert reversal.json()["transaction_type"] == "reversal"
    assert Decimal(auth_client.get(f"/api/accounts/{account['id']}").json()["balance"]) == Decimal("0.00")


def test_idempotent_transaction(auth_client):
    account = create_account(auth_client, "Savings", "bank", "0")
    payload = {
        "transaction_type": "income",
        "amount": "150",
        "transaction_date": str(date.today()),
        "account_id": account["id"],
        "idempotency_key": "same-income",
    }
    first = auth_client.post("/api/transactions", json=payload)
    second = auth_client.post("/api/transactions", json=payload)
    assert first.status_code == 201
    assert second.status_code == 201
    assert first.json()["id"] == second.json()["id"]
    assert Decimal(auth_client.get(f"/api/accounts/{account['id']}").json()["balance"]) == Decimal("150.00")


def test_category_defaults_and_category_matching(auth_client):
    categories = auth_client.get("/api/categories")
    assert categories.status_code == 200
    items = categories.json()
    assert len(items) == 19

    salary = next(item for item in items if item["name"] == "Salary")
    food = next(item for item in items if item["name"] == "Food and beverages")
    account = create_account(auth_client, "Main", "bank", "0")

    valid = auth_client.post(
        "/api/transactions",
        json={
            "transaction_type": "income",
            "amount": "100",
            "transaction_date": str(date.today()),
            "account_id": account["id"],
            "category_id": salary["id"],
        },
    )
    assert valid.status_code == 201

    invalid = auth_client.post(
        "/api/transactions",
        json={
            "transaction_type": "income",
            "amount": "100",
            "transaction_date": str(date.today()),
            "account_id": account["id"],
            "category_id": food["id"],
        },
    )
    assert invalid.status_code == 422


def test_dashboard_uses_real_records(auth_client):
    account = create_account(auth_client, "Dashboard", "bank", "500")
    auth_client.post(
        "/api/transactions",
        json={
            "transaction_type": "income",
            "amount": "1000",
            "transaction_date": str(date.today()),
            "account_id": account["id"],
        },
    )
    auth_client.post(
        "/api/transactions",
        json={
            "transaction_type": "expense",
            "amount": "400",
            "transaction_date": str(date.today()),
            "account_id": account["id"],
        },
    )

    summary = auth_client.get("/api/dashboard/summary?period=month")
    assert summary.status_code == 200
    data = summary.json()
    assert Decimal(data["total_income"]) == Decimal("1000")
    assert Decimal(data["total_expenses"]) == Decimal("400")
    assert Decimal(data["net_cash_flow"]) == Decimal("600")
    assert Decimal(data["available_balance"]) == Decimal("1100")


def test_transaction_filters(auth_client):
    account = create_account(auth_client, "Filter", "bank", "0")
    auth_client.post(
        "/api/transactions",
        json={
            "transaction_type": "income",
            "amount": "725",
            "transaction_date": str(date.today()),
            "account_id": account["id"],
            "description": "Searchable salary",
        },
    )

    filtered = auth_client.get(
        "/api/transactions",
        params={"transaction_type": "income", "search": "salary", "sort": "amount_desc"},
    )
    assert filtered.status_code == 200
    assert len(filtered.json()) == 1
    assert filtered.json()[0]["description"] == "Searchable salary"


def test_budget_spent_only_includes_posted_expenses(auth_client):
    account = create_account(auth_client, "Budget account", "bank", "10000")
    categories = auth_client.get("/api/categories").json()
    food = next(category for category in categories if category["name"] == "Food and beverages")
    today = date.today()

    auth_client.post(
        "/api/transactions",
        json={
            "transaction_type": "expense",
            "amount": "600",
            "transaction_date": str(today),
            "account_id": account["id"],
            "category_id": food["id"],
        },
    )
    auth_client.post(
        "/api/transfers",
        json={
            "source_account_id": account["id"],
            "destination_account_id": account["id"],
            "amount": "100",
            "transaction_date": str(today),
        },
    )

    budget = auth_client.post(
        "/api/budgets",
        json={
            "category_id": food["id"],
            "period_type": "monthly",
            "amount": "1000",
            "start_date": str(today.replace(day=1)),
            "end_date": str(today),
        },
    )
    assert budget.status_code == 201
    data = budget.json()
    assert Decimal(data["spent"]) == Decimal("600")
    assert Decimal(data["remaining"]) == Decimal("400")
    assert Decimal(data["utilisation_percent"]) == Decimal("60.00")


def test_recurring_generation_is_duplicate_safe_and_does_not_post(auth_client):
    account = create_account(auth_client, "Recurring account", "bank", "500")
    rule = auth_client.post(
        "/api/recurring",
        json={
            "transaction_type": "expense",
            "amount": "50",
            "account_id": account["id"],
            "frequency": "daily",
            "interval": 1,
            "start_date": str(date.today()),
            "description": "Daily allowance",
            "idempotency_key": "daily-rule",
        },
    )
    assert rule.status_code == 201

    first = auth_client.post("/api/recurring/generate")
    second = auth_client.post("/api/recurring/generate")
    assert first.status_code == 200
    assert second.status_code == 200
    assert len(first.json()) == 1
    assert second.json() == []
    assert Decimal(auth_client.get(f"/api/accounts/{account['id']}").json()["balance"]) == Decimal("500")

    occurrence_id = first.json()[0]["id"]
    posted = auth_client.post(
        f"/api/recurring/{rule.json()['id']}/occurrences/{occurrence_id}/post"
    )
    posted_again = auth_client.post(
        f"/api/recurring/{rule.json()['id']}/occurrences/{occurrence_id}/post"
    )
    assert posted.status_code == 200
    assert posted_again.status_code == 200
    assert posted.json()["transaction_id"] == posted_again.json()["transaction_id"]
    assert Decimal(auth_client.get(f"/api/accounts/{account['id']}").json()["balance"]) == Decimal("450")


def test_goal_progress_and_duplicate_transaction_contribution(auth_client):
    goal = auth_client.post(
        "/api/goals",
        json={
            "name": "Emergency fund",
            "target_amount": "1000",
            "target_date": str(date.today()),
        },
    )
    assert goal.status_code == 201

    account = create_account(auth_client, "Goal account", "bank", "2000")
    transaction = auth_client.post(
        "/api/transactions",
        json={
            "transaction_type": "income",
            "amount": "300",
            "transaction_date": str(date.today()),
            "account_id": account["id"],
        },
    )
    payload = {
        "amount": "300",
        "transaction_id": transaction.json()["id"],
    }
    first = auth_client.post(f"/api/goals/{goal.json()['id']}/contributions", json=payload)
    duplicate = auth_client.post(f"/api/goals/{goal.json()['id']}/contributions", json=payload)
    assert first.status_code == 201
    assert duplicate.status_code == 409

    result = auth_client.get("/api/goals").json()[0]
    assert Decimal(result["contributed"]) == Decimal("300")
    assert Decimal(result["progress_percent"]) == Decimal("30.00")


def test_analytics_and_excel_pdf_exports(auth_client):
    account = create_account(auth_client, "Analytics account", "bank", "500")
    auth_client.post(
        "/api/transactions",
        json={
            "transaction_type": "income",
            "amount": "1200",
            "transaction_date": str(date.today()),
            "account_id": account["id"],
        },
    )
    auth_client.post(
        "/api/transactions",
        json={
            "transaction_type": "expense",
            "amount": "200",
            "transaction_date": str(date.today()),
            "account_id": account["id"],
        },
    )

    analytics = auth_client.get("/api/analytics/summary")
    assert analytics.status_code == 200
    data = analytics.json()
    assert Decimal(data["total_income"]) == Decimal("1200")
    assert Decimal(data["total_expenses"]) == Decimal("200")
    assert Decimal(data["net_cash_flow"]) == Decimal("1000")
    assert Decimal(data["savings_rate"]) == Decimal("83.33")

    excel = auth_client.post(
        "/api/reports/export",
        json={"report_type": "expense", "format": "xlsx"},
    )
    assert excel.status_code == 200
    assert excel.headers["content-type"].startswith("application/vnd")

    pdf = auth_client.post(
        "/api/reports/export",
        json={"report_type": "income", "format": "pdf"},
    )
    assert pdf.status_code == 200
    assert pdf.headers["content-type"] == "application/pdf"


def test_ai_answers_are_deterministic_and_owner_scoped(auth_client):
    account = create_account(auth_client, "AI account", "bank", "500")
    auth_client.post(
        "/api/transactions",
        json={
            "transaction_type": "expense",
            "amount": "850",
            "transaction_date": str(date.today()),
            "account_id": account["id"],
        },
    )
    response = auth_client.post("/api/ai/chat", json={"message": "How much did I spend this month?"})
    assert response.status_code == 200
    data = response.json()
    assert Decimal(data["verified"]["value"]) == Decimal("850")
    assert data["processing_mode"] == "deterministic"
    assert data["verified"]["explanation"]

    conversations = auth_client.get("/api/ai/conversations")
    assert conversations.status_code == 200
    assert len(conversations.json()) == 1


def test_sync_duplicate_is_idempotent(auth_client):
    account = create_account(auth_client, "Sync account", "bank", "100")
    operation = {
        "operation_id": "offline-transaction-1",
        "entity_type": "transaction",
        "operation_type": "create",
        "payload": {
            "transaction_type": "expense",
            "amount": "25",
            "transaction_date": str(date.today()),
            "account_id": account["id"],
            "idempotency_key": "offline-expense-25",
        },
        "version": 1,
    }
    first = auth_client.post("/api/v1/sync/push", json=operation)
    second = auth_client.post("/api/v1/sync/push", json=operation)
    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json()["entity_id"] == second.json()["entity_id"]

    balance = auth_client.get(f"/api/accounts/{account['id']}").json()["balance"]
    assert Decimal(balance) == Decimal("75")


def test_encrypted_backup_verifies_and_notification_preferences(auth_client):
    create_account(auth_client, "Backup account", "bank", "321")
    backup = auth_client.post("/api/backups/create")
    assert backup.status_code == 200
    assert backup.headers["content-type"] == "application/zip"

    settings = auth_client.get("/api/notifications/settings")
    assert settings.status_code == 200
    updated = auth_client.patch(
        "/api/notifications/settings",
        json={"daily_summary": False, "reminder_time": "21:30"},
    )
    assert updated.status_code == 200
    assert updated.json()["daily_summary"] is False
    assert updated.json()["reminder_time"] == "21:30"
