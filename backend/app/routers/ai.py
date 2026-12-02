from datetime import date, timedelta
from decimal import Decimal
import re

import httpx
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.dependencies import get_current_user
from app.models import AIConversation, AIMessage, AIQueryLog, Account, Category, Transaction, User
from app.schemas import AIChatRequest, AIConversationResponse
from app.services.finance import account_balance

router = APIRouter(prefix="/api/ai", tags=["ai"])
settings = get_settings()


def resolve_dates(question: str) -> tuple[date, date]:
    today = date.today()
    lowered = question.lower()
    if "last month" in lowered:
        first_this_month = today.replace(day=1)
        end = first_this_month - timedelta(days=1)
        start = end.replace(day=1)
        return start, end
    if "this month" in lowered:
        return today.replace(day=1), today
    if "last year" in lowered:
        return date(today.year - 1, 1, 1), date(today.year - 1, 12, 31)
    if "this year" in lowered:
        return date(today.year, 1, 1), today
    match = re.search(r"(?:over|for|last)\s+(?P<count>\d+)\s+months?", lowered)
    if match:
        count = int(match.group("count"))
        start = today.replace(day=1) - timedelta(days=30 * (count - 1))
        return start, today
    return date.min, today


def verify_financial_answer(db: Session, user_id: str, question: str) -> dict:
    lowered = question.lower()
    start, end = resolve_dates(question)
    transactions = db.scalars(
        select(Transaction).where(
            Transaction.user_id == user_id,
            Transaction.status == "posted",
            Transaction.transaction_date >= start,
            Transaction.transaction_date <= end,
        )
    ).all()

    category_name = None
    category = None
    for candidate in db.scalars(select(Category).where(Category.user_id == user_id)).all():
        if candidate.name.lower() in lowered:
            category_name = candidate.name
            category = candidate
            break

    if "account" in lowered or "currently have" in lowered or "balance" in lowered:
        accounts = db.scalars(select(Account).where(Account.user_id == user_id, Account.is_active == True)).all()
        rows = [
            {"account": account.name, "balance": str(account_balance(db, user_id, account.id))}
            for account in accounts
        ]
        total = sum((Decimal(row["balance"]) for row in rows), Decimal("0"))
        return {
            "metric": "account_balance",
            "parameters": {"start": str(start), "end": str(end), "category": category_name},
            "value": str(total),
            "chart": {"type": "bar", "title": "Account balances", "data": rows},
            "evidence": [],
            "explanation": "Account totals use opening balances plus posted ledger credits minus posted ledger debits.",
        }

    expense = Decimal("0")
    income = Decimal("0")
    evidence = []
    for transaction in transactions:
        if category and transaction.category_id != category.id:
            continue
        if transaction.transaction_type == "expense":
            expense += transaction.amount
            evidence.append({"id": transaction.id, "date": str(transaction.transaction_date), "amount": str(transaction.amount), "description": transaction.description})
        elif transaction.transaction_type == "refund" and transaction.original_transaction_id:
            expense -= transaction.amount
        elif transaction.transaction_type == "income":
            income += transaction.amount

    expense = max(expense, Decimal("0"))
    if "income" in lowered or "earn" in lowered or "received" in lowered:
        metric = "total_income"
        value = income
    elif "saving" in lowered:
        metric = "savings"
        value = income - expense
    else:
        metric = "total_expense"
        value = expense
    return {
        "metric": metric,
        "parameters": {"start": str(start), "end": str(end), "category": category_name},
        "value": str(value),
        "chart": {
            "type": "bar",
            "title": f"{metric.replace('_', ' ').title()} evidence",
            "data": [{"period": str(start), "amount": str(value)}],
        },
        "evidence": evidence,
        "explanation": (
            f"Verified result for {start} through {end}. "
            "Included posted income or expenses only. Transfers, opening balances, pending records and reversed transactions are excluded."
        ),
    }


async def explain_with_provider(question: str, verified: dict) -> tuple[str, str]:
    provider = settings.ai_provider.lower()
    prompt = (
        "Explain this verified financial result. Do not calculate or alter any numbers. "
        f"Question: {question}\nVerified result: {verified}\n"
        "Clearly state that this is a verified historical calculation."
    )
    try:
        if provider == "ollama":
            async with httpx.AsyncClient(timeout=12) as client:
                response = await client.post(
                    f"{settings.ollama_base_url.rstrip('/')}/api/generate",
                    json={"model": settings.ollama_model, "prompt": prompt, "stream": False},
                )
                response.raise_for_status()
                return response.json().get("response", verified["explanation"]), "local"
        if provider == "cloud" and settings.cloud_api_url and settings.cloud_api_key:
            async with httpx.AsyncClient(timeout=12) as client:
                response = await client.post(
                    settings.cloud_api_url,
                    headers={"Authorization": f"Bearer {settings.cloud_api_key}", "Content-Type": "application/json"},
                    json={
                        "model": settings.cloud_model,
                        "messages": [
                            {"role": "system", "content": "Explain only verified financial data supplied by the application. Never invent numbers."},
                            {"role": "user", "content": prompt},
                        ],
                    },
                )
                response.raise_for_status()
                content = response.json()["choices"][0]["message"]["content"]
                return content, "cloud"
    except (httpx.HTTPError, KeyError, ValueError):
        pass
    return verified["explanation"], "deterministic"


@router.post("/chat")
async def chat(payload: AIChatRequest, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    conversation = None
    if payload.conversation_id:
        conversation = db.scalar(
            select(AIConversation).where(
                AIConversation.id == payload.conversation_id,
                AIConversation.user_id == current_user.id,
            )
        )
        if conversation is None:
            raise HTTPException(status_code=404, detail="Conversation not found")
    if conversation is None:
        conversation = AIConversation(user_id=current_user.id)
        db.add(conversation)
        db.flush()

    user_message = AIMessage(conversation_id=conversation.id, role="user", content=payload.message)
    db.add(user_message)
    db.flush()
    verified = verify_financial_answer(db, current_user.id, payload.message)
    explanation, actual_mode = await explain_with_provider(payload.message, verified)

    assistant_message = AIMessage(conversation_id=conversation.id, role="assistant", content=explanation)
    db.add(assistant_message)
    db.flush()
    log = AIQueryLog(
        message_id=assistant_message.id,
        metric=verified["metric"],
        query_parameters=verified["parameters"],
        result_metadata={"value": verified["value"], "chart_type": verified["chart"]["type"]},
        execution_status="success",
    )
    db.add(log)
    db.commit()

    return {
        "conversation_id": conversation.id,
        "message": {
            "id": assistant_message.id,
            "role": "assistant",
            "content": explanation,
        },
        "verified": verified,
        "processing_mode": actual_mode,
        "privacy_indicator": (
            "Cloud AI is active. Relevant financial query data may be sent to your configured external AI provider."
            if actual_mode == "cloud"
            else "Processing using your configured local AI model."
            if actual_mode == "local"
            else "Using verified deterministic financial analytics. No external AI provider was used."
        ),
    }


@router.get("/conversations", response_model=list[AIConversationResponse])
def conversations(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(
        select(AIConversation).where(AIConversation.user_id == current_user.id).order_by(AIConversation.updated_at.desc())
    ).all()
    return [AIConversationResponse.model_validate(row) for row in rows]


@router.get("/conversations/{conversation_id}/messages")
def conversation_messages(conversation_id: str, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    conversation = db.scalar(
        select(AIConversation).where(AIConversation.id == conversation_id, AIConversation.user_id == current_user.id)
    )
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    messages = db.scalars(
        select(AIMessage).where(AIMessage.conversation_id == conversation_id).order_by(AIMessage.created_at)
    ).all()
    return [{"id": item.id, "role": item.role, "content": item.content, "created_at": item.created_at} for item in messages]


@router.delete("/conversations/{conversation_id}", status_code=204)
def delete_conversation(conversation_id: str, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    conversation = db.scalar(
        select(AIConversation).where(AIConversation.id == conversation_id, AIConversation.user_id == current_user.id)
    )
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    db.delete(conversation)
    db.commit()
