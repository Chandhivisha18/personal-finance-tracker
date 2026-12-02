from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.dependencies import get_current_user
from app.models import Category, Transaction, User
from app.schemas import RefundCreate, TransactionCreate, TransactionResponse, TransactionUpdate
from app.services.finance import create_income_or_expense, create_refund, void_transaction

router = APIRouter(prefix="/api/transactions", tags=["transactions"])


@router.get("", response_model=list[TransactionResponse])
def list_transactions(
    start_date: date | None = None,
    end_date: date | None = None,
    transaction_type: str | None = Query(default=None, pattern="^(income|expense|transfer|refund|reversal)$"),
    account_id: str | None = None,
    category_id: str | None = None,
    search: str | None = None,
    sort: str = Query(default="date_desc", pattern="^(date_desc|date_asc|amount_desc|amount_asc)$"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[TransactionResponse]:
    query = select(Transaction).where(Transaction.user_id == current_user.id)
    if start_date:
        query = query.where(Transaction.transaction_date >= start_date)
    if end_date:
        query = query.where(Transaction.transaction_date <= end_date)
    if transaction_type:
        query = query.where(Transaction.transaction_type == transaction_type)
    if account_id:
        query = query.where(
            (Transaction.account_id == account_id)
            | (Transaction.destination_account_id == account_id)
        )
    if category_id:
        query = query.where(Transaction.category_id == category_id)
    if search:
        term = f"%{search.strip()}%"
        query = query.where(
            (Transaction.description.ilike(term))
            | (Transaction.notes.ilike(term))
        )
    sort_options = {
        "date_desc": (Transaction.transaction_date.desc(), Transaction.created_at.desc()),
        "date_asc": (Transaction.transaction_date.asc(), Transaction.created_at.asc()),
        "amount_desc": (Transaction.amount.desc(),),
        "amount_asc": (Transaction.amount.asc(),),
    }
    query = query.order_by(*sort_options[sort])
    transactions = db.scalars(query).all()
    return [TransactionResponse.model_validate(transaction) for transaction in transactions]


@router.post("", response_model=TransactionResponse, status_code=status.HTTP_201_CREATED)
def create_transaction(
    payload: TransactionCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TransactionResponse:
    if payload.category_id:
        category = db.scalar(
            select(Category).where(Category.id == payload.category_id, Category.user_id == current_user.id)
        )
        if category is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Category not found")
        required_type = "income" if payload.transaction_type == "income" else "expense"
        if payload.transaction_type in {"income", "expense"} and category.category_type != required_type:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Category type mismatch")
    transaction = create_income_or_expense(db, current_user.id, payload)
    return TransactionResponse.model_validate(transaction)


@router.get("/{transaction_id}", response_model=TransactionResponse)
def get_transaction(
    transaction_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TransactionResponse:
    transaction = db.scalar(
        select(Transaction).where(Transaction.id == transaction_id, Transaction.user_id == current_user.id)
    )
    if transaction is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transaction not found")
    return TransactionResponse.model_validate(transaction)


@router.patch("/{transaction_id}", response_model=TransactionResponse)
def update_transaction(
    transaction_id: str,
    payload: TransactionUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TransactionResponse:
    transaction = db.scalar(
        select(Transaction).where(Transaction.id == transaction_id, Transaction.user_id == current_user.id)
    )
    if transaction is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transaction not found")
    if transaction.status == "voided":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Voided transactions cannot be edited")
    if payload.description is not None:
        transaction.description = payload.description
    if payload.payment_method is not None:
        transaction.payment_method = payload.payment_method
    if payload.notes is not None:
        transaction.notes = payload.notes
    if payload.category_id is not None:
        if payload.category_id:
            category = db.scalar(
                select(Category).where(Category.id == payload.category_id, Category.user_id == current_user.id)
            )
            if category is None:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Category not found")
            required_type = "income" if transaction.transaction_type == "income" else "expense"
            if category.category_type != required_type:
                raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Category type mismatch")
        transaction.category_id = payload.category_id
    transaction.version += 1
    db.commit()
    db.refresh(transaction)
    return TransactionResponse.model_validate(transaction)


@router.post("/{transaction_id}/void", response_model=TransactionResponse)
def void_transaction_route(
    transaction_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TransactionResponse:
    reversal = void_transaction(db, current_user.id, transaction_id)
    return TransactionResponse.model_validate(reversal)


@router.post("/{transaction_id}/refund", response_model=TransactionResponse, status_code=status.HTTP_201_CREATED)
def refund_transaction(
    transaction_id: str,
    payload: RefundCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TransactionResponse:
    refund = create_refund(db, current_user.id, transaction_id, payload)
    return TransactionResponse.model_validate(refund)
