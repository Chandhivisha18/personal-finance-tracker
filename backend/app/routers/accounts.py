from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.dependencies import get_current_user
from app.models import Account, LedgerEntry, Transaction, User
from app.schemas import AccountCreate, AccountResponse, AccountUpdate, TransferCreate, TransactionResponse
from app.services.finance import account_balance, create_transfer

router = APIRouter(prefix="/api/accounts", tags=["accounts"])
transfer_router = APIRouter(prefix="/api", tags=["transfers"])


@router.get("", response_model=list[AccountResponse])
def list_accounts(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[AccountResponse]:
    accounts = db.scalars(select(Account).where(Account.user_id == current_user.id).order_by(Account.created_at)).all()
    return [
        AccountResponse(
            id=account.id,
            name=account.name,
            account_type=account.account_type,
            opening_balance=account.opening_balance,
            is_active=account.is_active,
            balance=account_balance(db, current_user.id, account.id),
        )
        for account in accounts
    ]


@router.post("", response_model=AccountResponse, status_code=status.HTTP_201_CREATED)
def create_account(
    payload: AccountCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AccountResponse:
    existing = db.scalar(
        select(Account).where(Account.user_id == current_user.id, Account.name == payload.name)
    )
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Account name already exists")
    account = Account(
        user_id=current_user.id,
        name=payload.name.strip(),
        account_type=payload.account_type,
        opening_balance=payload.opening_balance,
    )
    db.add(account)
    db.commit()
    db.refresh(account)
    return AccountResponse(
        id=account.id,
        name=account.name,
        account_type=account.account_type,
        opening_balance=account.opening_balance,
        is_active=account.is_active,
        balance=account_balance(db, current_user.id, account.id),
    )


@router.get("/{account_id}", response_model=AccountResponse)
def get_account(
    account_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AccountResponse:
    account = db.scalar(select(Account).where(Account.id == account_id, Account.user_id == current_user.id))
    if account is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Account not found")
    return AccountResponse(
        id=account.id,
        name=account.name,
        account_type=account.account_type,
        opening_balance=account.opening_balance,
        is_active=account.is_active,
        balance=account_balance(db, current_user.id, account.id),
    )


@router.patch("/{account_id}", response_model=AccountResponse)
def update_account(
    account_id: str,
    payload: AccountUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AccountResponse:
    account = db.scalar(select(Account).where(Account.id == account_id, Account.user_id == current_user.id))
    if account is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Account not found")
    if payload.name is not None:
        account.name = payload.name.strip()
    if payload.account_type is not None:
        account.account_type = payload.account_type
    if payload.is_active is not None:
        account.is_active = payload.is_active
    db.commit()
    db.refresh(account)
    return AccountResponse(
        id=account.id,
        name=account.name,
        account_type=account.account_type,
        opening_balance=account.opening_balance,
        is_active=account.is_active,
        balance=account_balance(db, current_user.id, account.id),
    )


@router.get("/{account_id}/statement", response_model=list[TransactionResponse])
def account_statement(
    account_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[TransactionResponse]:
    account = db.scalar(select(Account).where(Account.id == account_id, Account.user_id == current_user.id))
    if account is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Account not found")
    entries = db.scalars(
        select(LedgerEntry)
        .join(Transaction, LedgerEntry.transaction_id == Transaction.id)
        .where(LedgerEntry.account_id == account_id, Transaction.user_id == current_user.id)
        .order_by(Transaction.transaction_date.desc(), Transaction.created_at.desc())
    ).all()
    transaction_ids = list(dict.fromkeys(entry.transaction_id for entry in entries))
    transactions = db.scalars(
        select(Transaction).where(Transaction.id.in_(transaction_ids))
    ).all() if transaction_ids else []
    return [TransactionResponse.model_validate(transaction) for transaction in transactions]


@transfer_router.post("/transfers", response_model=TransactionResponse, status_code=status.HTTP_201_CREATED)
def transfer(
    payload: TransferCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TransactionResponse:
    return TransactionResponse.model_validate(create_transfer(db, current_user.id, payload))
