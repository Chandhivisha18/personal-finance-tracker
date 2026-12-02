from io import BytesIO
from datetime import date

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from openpyxl import Workbook
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.dependencies import get_current_user
from app.models import Account, Category, Transaction, User
from app.schemas import ReportExportRequest

router = APIRouter(prefix="/api/reports", tags=["reports"])


def filtered_transactions(
    db: Session,
    user_id: str,
    start_date: date | None,
    end_date: date | None,
) -> list[Transaction]:
    query = select(Transaction).where(
        Transaction.user_id == user_id,
        Transaction.status == "posted",
    )
    if start_date:
        query = query.where(Transaction.transaction_date >= start_date)
    if end_date:
        query = query.where(Transaction.transaction_date <= end_date)
    return list(db.scalars(query.order_by(Transaction.transaction_date.desc())).all())


def transaction_rows(db: Session, user_id: str, transactions: list[Transaction]) -> list[list[object]]:
    rows: list[list[object]] = [["Date", "Type", "Description", "Category", "Amount", "Status"]]
    for transaction in transactions:
        category = db.get(Category, transaction.category_id) if transaction.category_id else None
        rows.append([
            transaction.transaction_date.isoformat(),
            transaction.transaction_type,
            transaction.description or "",
            category.name if category and category.user_id == user_id else "",
            str(transaction.amount),
            transaction.status,
        ])
    return rows


@router.post("/export")
def export_report(
    payload: ReportExportRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    transactions = filtered_transactions(db, current_user.id, payload.start_date, payload.end_date)
    if payload.report_type == "income":
        transactions = [item for item in transactions if item.transaction_type == "income"]
    elif payload.report_type == "expense":
        transactions = [item for item in transactions if item.transaction_type in {"expense", "refund"}]

    rows = transaction_rows(db, current_user.id, transactions)
    if payload.format == "xlsx":
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = payload.report_type.title()
        for row in rows:
            sheet.append(row)
        output = BytesIO()
        workbook.save(output)
        output.seek(0)
        return StreamingResponse(
            output,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f"attachment; filename={payload.report_type}-report.xlsx"},
        )

    output = BytesIO()
    pdf = canvas.Canvas(output, pagesize=A4)
    width, height = A4
    pdf.setFont("Helvetica-Bold", 14)
    pdf.drawString(40, height - 50, f"{payload.report_type.title()} Financial Report")
    pdf.setFont("Helvetica", 9)
    y = height - 80
    for row in rows[:60]:
        pdf.drawString(40, y, " | ".join(str(value) for value in row))
        y -= 16
        if y < 40:
            pdf.showPage()
            y = height - 50
    pdf.save()
    output.seek(0)
    return StreamingResponse(
        output,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename={payload.report_type}-report.pdf"},
    )
