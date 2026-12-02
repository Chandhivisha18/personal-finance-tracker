import hashlib
import json
import os
import zipfile
from io import BytesIO
from pathlib import Path

from cryptography.fernet import Fernet
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.dependencies import get_current_user
from app.models import Account, BackupRecord, Category, FinancialGoal, LedgerEntry, Transaction, User

router = APIRouter(prefix="/api/backups", tags=["backups"])
BACKUP_DIR = Path(os.getenv("BACKUP_DIR", "./backups"))


def encryption_key() -> bytes:
    secret = get_settings().jwt_secret.encode()
    digest = hashlib.sha256(secret).digest()
    return Fernet(base64_url(digest))


def base64_url(raw: bytes) -> bytes:
    import base64
    return base64.urlsafe_b64encode(raw)


def snapshot(db: Session, user_id: str) -> dict:
    accounts = db.scalars(select(Account).where(Account.user_id == user_id)).all()
    categories = db.scalars(select(Category).where(Category.user_id == user_id)).all()
    transactions = db.scalars(select(Transaction).where(Transaction.user_id == user_id)).all()
    goals = db.scalars(select(FinancialGoal).where(FinancialGoal.user_id == user_id)).all()
    return {
        "schema_version": 1,
        "accounts": [
            {"id": item.id, "name": item.name, "account_type": item.account_type, "opening_balance": str(item.opening_balance), "is_active": item.is_active}
            for item in accounts
        ],
        "categories": [
            {"id": item.id, "name": item.name, "category_type": item.category_type, "parent_id": item.parent_id, "icon": item.icon, "is_active": item.is_active}
            for item in categories
        ],
        "transactions": [
            {
                "id": item.id, "transaction_type": item.transaction_type, "category_id": item.category_id,
                "account_id": item.account_id, "destination_account_id": item.destination_account_id,
                "original_transaction_id": item.original_transaction_id, "amount": str(item.amount),
                "description": item.description, "transaction_date": str(item.transaction_date),
                "status": item.status, "idempotency_key": item.idempotency_key, "version": item.version,
            }
            for item in transactions
        ],
        "goals": [
            {"id": item.id, "name": item.name, "target_amount": str(item.target_amount), "target_date": str(item.target_date), "status": item.status}
            for item in goals
        ],
    }


@router.post("/create")
def create_backup(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    data = json.dumps(snapshot(db, current_user.id), sort_keys=True).encode()
    encrypted = encryption_key().encrypt(data)
    checksum = hashlib.sha256(encrypted).hexdigest()
    manifest = json.dumps({"schema_version": 1, "checksum": checksum, "algorithm": "Fernet-SHA256"}).encode()
    output = BytesIO()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("backup/manifest.json", manifest)
        archive.writestr("backup/database.json.enc", encrypted)
        archive.writestr("backup/checksum.txt", checksum)
    output.seek(0)
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    record = BackupRecord(
        user_id=current_user.id,
        backup_type="local",
        location=f"encrypted://{current_user.id}/{checksum}.zip",
        checksum=checksum,
    )
    db.add(record)
    db.commit()
    filename = f"PersonalFinance_Backup_{current_user.id[:8]}.zip"
    return StreamingResponse(output, media_type="application/zip", headers={"Content-Disposition": f"attachment; filename={filename}"})


@router.post("/restore/verify")
async def verify_restore(
    archive: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
):
    content = await archive.read()
    try:
        with zipfile.ZipFile(BytesIO(content)) as zipped:
            manifest = json.loads(zipped.read("backup/manifest.json"))
            encrypted = zipped.read("backup/database.json.enc")
            checksum = zipped.read("backup/checksum.txt").decode().strip()
        if manifest["schema_version"] != 1:
            raise HTTPException(status_code=422, detail="Unsupported backup schema")
        actual = hashlib.sha256(encrypted).hexdigest()
        if checksum != manifest["checksum"] or actual != checksum:
            raise HTTPException(status_code=422, detail="Backup checksum mismatch")
        payload = json.loads(encryption_key().decrypt(encrypted))
        return {
            "valid": True,
            "schema_version": payload["schema_version"],
            "accounts": len(payload["accounts"]),
            "categories": len(payload["categories"]),
            "transactions": len(payload["transactions"]),
            "goals": len(payload["goals"]),
        }
    except (zipfile.BadZipFile, KeyError, json.JSONDecodeError, ValueError):
        raise HTTPException(status_code=422, detail="Invalid or corrupted backup archive")


@router.post("/restore/confirm")
async def restore_backup(
    archive: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    content = await archive.read()
    try:
        with zipfile.ZipFile(BytesIO(content)) as zipped:
            manifest = json.loads(zipped.read("backup/manifest.json"))
            encrypted = zipped.read("backup/database.json.enc")
            checksum = zipped.read("backup/checksum.txt").decode().strip()
        actual = hashlib.sha256(encrypted).hexdigest()
        if manifest.get("schema_version") != 1 or checksum != manifest.get("checksum") or actual != checksum:
            raise HTTPException(status_code=422, detail="Invalid or corrupted backup archive")
        payload = json.loads(encryption_key().decrypt(encrypted))
    except (zipfile.BadZipFile, KeyError, json.JSONDecodeError, ValueError):
        raise HTTPException(status_code=422, detail="Invalid or corrupted backup archive")

    ledger_entries = db.scalars(
        select(LedgerEntry).join(Transaction, LedgerEntry.transaction_id == Transaction.id).where(Transaction.user_id == current_user.id)
    ).all()
    for entry in ledger_entries:
        db.delete(entry)
    transactions = db.scalars(select(Transaction).where(Transaction.user_id == current_user.id)).all()
    for transaction in transactions:
        db.delete(transaction)
    accounts = db.scalars(select(Account).where(Account.user_id == current_user.id)).all()
    for account in accounts:
        db.delete(account)
    categories = db.scalars(select(Category).where(Category.user_id == current_user.id)).all()
    for category in categories:
        db.delete(category)
    goals = db.scalars(select(FinancialGoal).where(FinancialGoal.user_id == current_user.id)).all()
    for goal in goals:
        db.delete(goal)
    db.flush()

    for category_data in payload["categories"]:
        db.add(Category(
            id=category_data["id"], user_id=current_user.id, name=category_data["name"],
            category_type=category_data["category_type"], parent_id=category_data["parent_id"],
            icon=category_data["icon"], is_active=category_data["is_active"],
        ))
    db.flush()
    for account_data in payload["accounts"]:
        db.add(Account(
            id=account_data["id"], user_id=current_user.id, name=account_data["name"],
            account_type=account_data["account_type"], opening_balance=account_data["opening_balance"],
            is_active=account_data["is_active"],
        ))
    db.flush()
    for transaction_data in payload["transactions"]:
        transaction = Transaction(
            id=transaction_data["id"], user_id=current_user.id,
            transaction_type=transaction_data["transaction_type"],
            category_id=transaction_data["category_id"], account_id=transaction_data["account_id"],
            destination_account_id=transaction_data["destination_account_id"],
            original_transaction_id=transaction_data["original_transaction_id"],
            amount=transaction_data["amount"], description=transaction_data["description"],
            transaction_date=transaction_data["transaction_date"], status=transaction_data["status"],
            idempotency_key=transaction_data["idempotency_key"], version=transaction_data["version"],
        )
        db.add(transaction)
        db.flush()
        if transaction.status == "posted":
            if transaction.transaction_type == "income":
                db.add(LedgerEntry(transaction_id=transaction.id, account_id=transaction.account_id, entry_type="credit", amount=transaction.amount))
            elif transaction.transaction_type == "expense":
                db.add(LedgerEntry(transaction_id=transaction.id, account_id=transaction.account_id, entry_type="debit", amount=transaction.amount))
            elif transaction.transaction_type == "refund":
                db.add(LedgerEntry(transaction_id=transaction.id, account_id=transaction.account_id, entry_type="credit", amount=transaction.amount))
            elif transaction.transaction_type == "transfer" and transaction.destination_account_id:
                db.add(LedgerEntry(transaction_id=transaction.id, account_id=transaction.account_id, entry_type="debit", amount=transaction.amount))
                db.add(LedgerEntry(transaction_id=transaction.id, account_id=transaction.destination_account_id, entry_type="credit", amount=transaction.amount))
    db.commit()
    return {
        "restored": True,
        "transactions": len(payload["transactions"]),
        "accounts": len(payload["accounts"]),
        "categories": len(payload["categories"]),
        "goals": len(payload["goals"]),
    }
