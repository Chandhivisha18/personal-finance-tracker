from datetime import date, timedelta
from dateutil.relativedelta import relativedelta

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.dependencies import get_current_user
from app.models import Account, Category, RecurringOccurrence, RecurringRule, Transaction, User
from app.schemas import (
    RecurringCreate,
    RecurringOccurrenceResponse,
    RecurringResponse,
    RecurringUpdate,
)
from app.services.finance import create_income_or_expense, create_transfer
from app.schemas import TransactionCreate, TransferCreate

router = APIRouter(prefix="/api/recurring", tags=["recurring"])


def next_run(current: date, frequency: str, interval: int) -> date:
    if frequency == "daily":
        return current + timedelta(days=interval)
    if frequency == "weekly":
        return current + timedelta(weeks=interval)
    if frequency == "monthly":
        return current + relativedelta(months=interval)
    if frequency == "yearly":
        return current + relativedelta(years=interval)
    return current + timedelta(days=interval)


@router.get("", response_model=list[RecurringResponse])
def list_rules(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[RecurringResponse]:
    rules = db.scalars(
        select(RecurringRule).where(RecurringRule.user_id == current_user.id).order_by(RecurringRule.next_run_at)
    ).all()
    return [RecurringResponse.model_validate(rule) for rule in rules]


@router.post("", response_model=RecurringResponse, status_code=status.HTTP_201_CREATED)
def create_rule(
    payload: RecurringCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RecurringResponse:
    if payload.end_date and payload.end_date < payload.start_date:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="End date precedes start date")
    if payload.idempotency_key:
        existing = db.scalar(
            select(RecurringRule).where(
                RecurringRule.user_id == current_user.id,
                RecurringRule.idempotency_key == payload.idempotency_key,
            )
        )
        if existing:
            return RecurringResponse.model_validate(existing)
    account = db.scalar(select(Account).where(Account.id == payload.account_id, Account.user_id == current_user.id))
    if account is None or not account.is_active:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Active source account not found")
    if payload.transaction_type == "transfer":
        if not payload.destination_account_id:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Transfer requires destination account")
        destination = db.scalar(
            select(Account).where(
                Account.id == payload.destination_account_id,
                Account.user_id == current_user.id,
            )
        )
        if destination is None or not destination.is_active or destination.id == account.id:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid destination account")
    if payload.category_id:
        category = db.scalar(
            select(Category).where(Category.id == payload.category_id, Category.user_id == current_user.id)
        )
        if category is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Category not found")
        if payload.transaction_type != "transfer" and category.category_type != payload.transaction_type:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Category type mismatch")
    rule = RecurringRule(
        user_id=current_user.id,
        transaction_type=payload.transaction_type,
        amount=payload.amount,
        category_id=payload.category_id,
        account_id=payload.account_id,
        destination_account_id=payload.destination_account_id,
        frequency=payload.frequency,
        interval=payload.interval,
        start_date=payload.start_date,
        end_date=payload.end_date,
        next_run_at=payload.start_date,
        description=payload.description,
        status="active",
        idempotency_key=payload.idempotency_key,
    )
    db.add(rule)
    db.commit()
    db.refresh(rule)
    return RecurringResponse.model_validate(rule)


@router.patch("/{rule_id}", response_model=RecurringResponse)
def update_rule(
    rule_id: str,
    payload: RecurringUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RecurringResponse:
    rule = db.scalar(select(RecurringRule).where(RecurringRule.id == rule_id, RecurringRule.user_id == current_user.id))
    if rule is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Recurring rule not found")
    if payload.amount is not None:
        rule.amount = payload.amount
    if payload.end_date is not None:
        if payload.end_date < rule.start_date:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="End date precedes start date")
        rule.end_date = payload.end_date
    if payload.status is not None:
        rule.status = payload.status
    if payload.description is not None:
        rule.description = payload.description
    db.commit()
    db.refresh(rule)
    return RecurringResponse.model_validate(rule)


@router.post("/generate", response_model=list[RecurringOccurrenceResponse])
def generate_occurrences(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[RecurringOccurrenceResponse]:
    today = date.today()
    rules = db.scalars(
        select(RecurringRule).where(
            RecurringRule.user_id == current_user.id,
            RecurringRule.status == "active",
        )
    ).all()
    generated: list[RecurringOccurrence] = []
    for rule in rules:
        scheduled = rule.next_run_at
        while scheduled <= today and (rule.end_date is None or scheduled <= rule.end_date):
            occurrence = db.scalar(
                select(RecurringOccurrence).where(
                    RecurringOccurrence.recurring_rule_id == rule.id,
                    RecurringOccurrence.scheduled_at == scheduled,
                )
            )
            if occurrence is None:
                occurrence = RecurringOccurrence(
                    recurring_rule_id=rule.id,
                    scheduled_at=scheduled,
                    status="scheduled",
                )
                db.add(occurrence)
                db.flush()
                generated.append(occurrence)
            scheduled = next_run(scheduled, rule.frequency, rule.interval)
        rule.next_run_at = scheduled
    db.commit()
    for occurrence in generated:
        db.refresh(occurrence)
    return [RecurringOccurrenceResponse.model_validate(occurrence) for occurrence in generated]


@router.get("/{rule_id}/occurrences", response_model=list[RecurringOccurrenceResponse])
def list_occurrences(
    rule_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[RecurringOccurrenceResponse]:
    rule = db.scalar(select(RecurringRule).where(RecurringRule.id == rule_id, RecurringRule.user_id == current_user.id))
    if rule is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Recurring rule not found")
    occurrences = db.scalars(
        select(RecurringOccurrence)
        .where(RecurringOccurrence.recurring_rule_id == rule_id)
        .order_by(RecurringOccurrence.scheduled_at)
    ).all()
    return [RecurringOccurrenceResponse.model_validate(occurrence) for occurrence in occurrences]


@router.post("/{rule_id}/occurrences/{occurrence_id}/post")
def post_occurrence(
    rule_id: str,
    occurrence_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    rule = db.scalar(select(RecurringRule).where(RecurringRule.id == rule_id, RecurringRule.user_id == current_user.id))
    occurrence = db.scalar(
        select(RecurringOccurrence).where(
            RecurringOccurrence.id == occurrence_id,
            RecurringOccurrence.recurring_rule_id == rule_id,
        )
    )
    if rule is None or occurrence is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Recurring occurrence not found")
    if occurrence.status == "posted":
        if occurrence.transaction_id is None:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Occurrence posting is incomplete")
        return {"transaction_id": occurrence.transaction_id, "status": "posted"}

    idempotency_key = f"recurring:{rule.id}:{occurrence.scheduled_at.isoformat()}"
    if rule.transaction_type == "transfer":
        payload = TransferCreate(
            source_account_id=rule.account_id,
            destination_account_id=rule.destination_account_id,
            amount=rule.amount,
            transaction_date=occurrence.scheduled_at,
            description=rule.description,
            idempotency_key=idempotency_key,
        )
        transaction = create_transfer(db, current_user.id, payload)
    else:
        payload = TransactionCreate(
            transaction_type=rule.transaction_type,
            amount=rule.amount,
            transaction_date=occurrence.scheduled_at,
            account_id=rule.account_id,
            category_id=rule.category_id,
            description=rule.description,
            idempotency_key=idempotency_key,
        )
        transaction = create_income_or_expense(db, current_user.id, payload)
    transaction.recurring_rule_id = rule.id
    db.commit()
    occurrence.transaction_id = transaction.id
    occurrence.status = "posted"
    db.commit()
    return {"transaction_id": transaction.id, "status": "posted"}
