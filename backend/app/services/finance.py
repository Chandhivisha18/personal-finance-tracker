from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Account, LedgerEntry, Transaction


CENT = Decimal("0.01")


def money(value: Decimal) -> Decimal:
    return value.quantize(CENT)


def find_owned_account(db: Session, user_id: str, account_id: str) -> Account:
    account = db.scalar(select(Account).where(Account.id == account_id, Account.user_id == user_id))
    if account is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Account not found")
    return account


def account_balance(db: Session, user_id: str, account_id: str) -> Decimal:
    account = find_owned_account(db, user_id, account_id)
    entries = db.scalars(
        select(LedgerEntry)
        .join(Transaction, LedgerEntry.transaction_id == Transaction.id)
        .where(
            LedgerEntry.account_id == account_id,
            Transaction.user_id == user_id,
            Transaction.status == "posted",
            Transaction.transaction_type != "reversal",
        )
    ).all()
    balance = money(account.opening_balance)
    for entry in entries:
        if entry.entry_type == "credit":
            balance += entry.amount
        else:
            balance -= entry.amount
    return money(balance)


def get_existing_idempotent(db: Session, user_id: str, idempotency_key: str | None) -> Transaction | None:
    if not idempotency_key:
        return None
    return db.scalar(
        select(Transaction).where(
            Transaction.user_id == user_id,
            Transaction.idempotency_key == idempotency_key,
        )
    )


def add_ledger_entry(
    db: Session,
    transaction: Transaction,
    account_id: str,
    entry_type: str,
    amount: Decimal,
) -> LedgerEntry:
    entry = LedgerEntry(
        transaction_id=transaction.id,
        account_id=account_id,
        entry_type=entry_type,
        amount=money(amount),
    )
    db.add(entry)
    return entry


def create_income_or_expense(db: Session, user_id: str, payload) -> Transaction:
    existing = get_existing_idempotent(db, user_id, payload.idempotency_key)
    if existing is not None:
        return existing
    if payload.transaction_type not in {"income", "expense"}:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Use transfer or refund endpoint")
    account = find_owned_account(db, user_id, payload.account_id)
    if not account.is_active:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Account is inactive")

    transaction = Transaction(
        user_id=user_id,
        transaction_type=payload.transaction_type,
        category_id=payload.category_id,
        account_id=account.id,
        amount=money(payload.amount),
        description=payload.description,
        transaction_date=payload.transaction_date,
        payment_method=payload.payment_method,
        notes=payload.notes,
        status="posted",
        idempotency_key=payload.idempotency_key,
    )
    db.add(transaction)
    db.flush()
    entry_type = "credit" if payload.transaction_type == "income" else "debit"
    add_ledger_entry(db, transaction, account.id, entry_type, transaction.amount)
    db.commit()
    db.refresh(transaction)
    return transaction


def create_transfer(db: Session, user_id: str, payload) -> Transaction:
    existing = get_existing_idempotent(db, user_id, payload.idempotency_key)
    if existing is not None:
        return existing
    source = find_owned_account(db, user_id, payload.source_account_id)
    destination = find_owned_account(db, user_id, payload.destination_account_id)
    if source.id == destination.id:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Source and destination must differ")
    if not source.is_active or not destination.is_active:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Both accounts must be active")

    transaction = Transaction(
        user_id=user_id,
        transaction_type="transfer",
        account_id=source.id,
        destination_account_id=destination.id,
        amount=money(payload.amount),
        description=payload.description,
        transaction_date=payload.transaction_date,
        status="posted",
        idempotency_key=payload.idempotency_key,
    )
    db.add(transaction)
    db.flush()
    add_ledger_entry(db, transaction, source.id, "debit", transaction.amount)
    add_ledger_entry(db, transaction, destination.id, "credit", transaction.amount)
    db.commit()
    db.refresh(transaction)
    return transaction


def create_refund(db: Session, user_id: str, original_id: str, payload) -> Transaction:
    existing = get_existing_idempotent(db, user_id, payload.idempotency_key)
    if existing is not None:
        return existing
    original = db.get(Transaction, original_id)
    if original is None or original.user_id != user_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Original transaction not found")
    if original.transaction_type != "expense" or original.status != "posted":
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Only posted expenses can be refunded")
    if original.account_id is None:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Original expense has no account")

    refunded = db.scalar(
        select(Transaction)
        .where(
            Transaction.original_transaction_id == original.id,
            Transaction.transaction_type == "refund",
            Transaction.status == "posted",
        )
    )
    refunded_amount = Decimal("0")
    for refund in db.scalars(
        select(Transaction).where(
            Transaction.original_transaction_id == original.id,
            Transaction.transaction_type == "refund",
            Transaction.status == "posted",
        )
    ):
        refunded_amount += refund.amount
    remaining = original.amount - refunded_amount
    if money(payload.amount) > remaining:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Refund exceeds the remaining expense")

    transaction = Transaction(
        user_id=user_id,
        transaction_type="refund",
        account_id=original.account_id,
        original_transaction_id=original.id,
        category_id=original.category_id,
        amount=money(payload.amount),
        description=payload.description,
        transaction_date=payload.transaction_date,
        status="posted",
        idempotency_key=payload.idempotency_key,
    )
    db.add(transaction)
    db.flush()
    add_ledger_entry(db, transaction, original.account_id, "credit", transaction.amount)
    db.commit()
    db.refresh(transaction)
    return transaction


def void_transaction(db: Session, user_id: str, transaction_id: str) -> Transaction:
    original = db.get(Transaction, transaction_id)
    if original is None or original.user_id != user_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transaction not found")
    if original.status == "voided":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Transaction is already voided")
    if original.transaction_type == "reversal":
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="A reversal cannot be voided")

    reversal = Transaction(
        user_id=user_id,
        transaction_type="reversal",
        account_id=original.account_id,
        destination_account_id=original.destination_account_id,
        original_transaction_id=original.id,
        category_id=original.category_id,
        amount=original.amount,
        description=f"Reversal of transaction {original.id}",
        transaction_date=original.transaction_date,
        status="posted",
    )
    db.add(reversal)
    db.flush()

    original_entries = db.scalars(
        select(LedgerEntry).where(LedgerEntry.transaction_id == original.id)
    ).all()
    for entry in original_entries:
        opposite = "debit" if entry.entry_type == "credit" else "credit"
        add_ledger_entry(db, reversal, entry.account_id, opposite, entry.amount)

    original.status = "voided"
    original.version += 1
    db.commit()
    db.refresh(reversal)
    return reversal
