from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.dependencies import get_current_user
from app.models import SyncOperation, Transaction, User
from app.schemas import SyncPushRequest, TransactionCreate
from app.services.finance import create_income_or_expense

router = APIRouter(prefix="/api/v1/sync", tags=["sync"])


@router.post("/push")
def push(payload: SyncPushRequest, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    existing = db.scalar(
        select(SyncOperation).where(
            SyncOperation.user_id == current_user.id,
            SyncOperation.operation_id == payload.operation_id,
        )
    )
    if existing:
        return {
            "operation_id": payload.operation_id,
            "status": existing.status,
            "entity_id": existing.entity_id,
            "error": existing.error_message,
            "duplicate": True,
        }
    operation = SyncOperation(
        user_id=current_user.id,
        operation_id=payload.operation_id,
        entity_type=payload.entity_type,
        entity_id=payload.entity_id,
        operation_type=payload.operation_type,
        status="received",
        payload=payload.payload,
    )
    db.add(operation)
    db.flush()
    try:
        if payload.entity_type != "transaction" or payload.operation_type not in {"create", "update", "void"}:
            operation.status = "rejected"
            operation.error_message = "Unsupported sync operation"
            db.commit()
            return {
                "operation_id": payload.operation_id,
                "status": "rejected",
                "entity_id": None,
                "error": operation.error_message,
            }
        if payload.operation_type == "update" and payload.entity_id:
            transaction = db.scalar(
                select(Transaction).where(
                    Transaction.id == payload.entity_id,
                    Transaction.user_id == current_user.id,
                )
            )
            if transaction is None:
                raise HTTPException(status_code=404, detail="Transaction not found")
            if transaction.version != payload.version:
                operation.status = "conflict"
                operation.error_message = (
                    f"Version conflict: server is {transaction.version}, client is {payload.version}"
                )
                db.commit()
                return {
                    "operation_id": payload.operation_id,
                    "status": "conflict",
                    "entity_id": transaction.id,
                    "error": operation.error_message,
                }
            for field in ("description", "payment_method", "notes", "category_id"):
                if field in payload.payload:
                    setattr(transaction, field, payload.payload[field])
            transaction.version += 1
            db.commit()
            operation.status = "synced"
            operation.entity_id = transaction.id
            db.commit()
            return {"operation_id": payload.operation_id, "status": "synced", "entity_id": transaction.id}

        if payload.operation_type == "void" and payload.entity_id:
            from app.services.finance import void_transaction
            reversal = void_transaction(db, current_user.id, payload.entity_id)
            operation.status = "synced"
            operation.entity_id = reversal.id
            db.commit()
            return {"operation_id": payload.operation_id, "status": "synced", "entity_id": reversal.id}

        transaction_payload = TransactionCreate(**payload.payload)
        transaction = create_income_or_expense(db, current_user.id, transaction_payload)
        operation.status = "synced"
        operation.entity_id = transaction.id
        db.commit()
        return {"operation_id": payload.operation_id, "status": "synced", "entity_id": transaction.id}
    except HTTPException as exc:
        operation.status = "rejected"
        operation.error_message = str(exc.detail)
        db.commit()
        return {
            "operation_id": payload.operation_id,
            "status": "rejected",
            "entity_id": payload.entity_id,
            "error": operation.error_message,
        }


@router.get("/pull")
def pull(
    cursor: str | None = None,
    limit: int = 200,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    query = select(Transaction).where(Transaction.user_id == current_user.id)
    if cursor:
        try:
            after = datetime.fromisoformat(cursor)
            query = query.where(Transaction.updated_at > after)
        except ValueError:
            raise HTTPException(status_code=422, detail="Invalid cursor")
    transactions = db.scalars(
        query.order_by(Transaction.updated_at.asc()).limit(min(max(limit, 1), 500))
    ).all()
    next_cursor = transactions[-1].updated_at.isoformat() if transactions else cursor
    return {
        "cursor": next_cursor,
        "items": [
            {
                "id": transaction.id,
                "entity_type": "transaction",
                "entity_id": transaction.id,
                "updated_at": transaction.updated_at,
                "payload": {
                    "transaction_type": transaction.transaction_type,
                    "amount": str(transaction.amount),
                    "description": transaction.description,
                    "transaction_date": str(transaction.transaction_date),
                    "status": transaction.status,
                    "account_id": transaction.account_id,
                    "destination_account_id": transaction.destination_account_id,
                    "category_id": transaction.category_id,
                    "version": transaction.version,
                },
            }
            for transaction in transactions
        ],
    }
