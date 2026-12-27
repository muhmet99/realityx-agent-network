from datetime import datetime, timezone
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, select, func, text
from sqlalchemy.orm import Mapped, Session, mapped_column
from sqlalchemy.exc import IntegrityError

from auth import AuditEvent, Base, User, current_user, get_db
from business import Branch, Sale, Expense, CashMovement, current_cash_on_hand, require_branch
from accounting import post_source_journal

router = APIRouter(prefix="/v1", tags=["cash-sessions"])


class CashSession(Base):
    __tablename__ = "cash_sessions"
    __table_args__ = (Index("uq_cash_session_one_open_per_branch", "branch_id", unique=True,
                            sqlite_where=text("status = 'open'"),
                            postgresql_where=text("status = 'open'")),)
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    opened_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    closed_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    status: Mapped[str] = mapped_column(String(12), default="open", index=True)
    opening_balance_toman: Mapped[int] = mapped_column(Integer)
    expected_balance_toman: Mapped[int | None] = mapped_column(Integer, nullable=True)
    counted_balance_toman: Mapped[int | None] = mapped_column(Integer, nullable=True)
    discrepancy_toman: Mapped[int | None] = mapped_column(Integer, nullable=True)
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class OpenSessionInput(BaseModel):
    branch_id: int = Field(ge=1, le=9)
    opening_balance_toman: int = Field(ge=0, le=1_000_000_000_000)


class CloseSessionInput(BaseModel):
    counted_balance_toman: int = Field(ge=0, le=1_000_000_000_000)


def cash_access(user: User, branch_id: int, db: Session):
    require_branch(user, branch_id, db)
    if user.role not in {"owner", "branch_manager", "accountant"}:
        raise HTTPException(status_code=403, detail="مدیریت صندوق برای نقش شما مجاز نیست.")


def session_expected_balance(session: CashSession, db: Session) -> int:
    def total(model, *filters):
        value = db.scalar(select(func.coalesce(func.sum(model.amount_toman), 0)).where(
            model.branch_id == session.branch_id, model.created_at >= session.opened_at, *filters))
        return int(value or 0)
    cash_sales = total(Sale, Sale.payment_method == "cash")
    cash_expenses = total(Expense, Expense.payment_method == "cash")
    deposits = total(CashMovement, CashMovement.movement_type == "deposit")
    withdrawals = total(CashMovement, CashMovement.movement_type == "withdrawal")
    return session.opening_balance_toman + cash_sales - cash_expenses + deposits - withdrawals


@router.post("/cash-sessions/open", status_code=201)
def open_cash_session(data: OpenSessionInput, user: User = Depends(current_user),
                      db: Session = Depends(get_db)):
    cash_access(user, data.branch_id, db)
    # Lock the branch row on databases that support SELECT FOR UPDATE.
    db.scalar(select(Branch).where(Branch.id == data.branch_id).with_for_update())
    existing = db.scalar(select(CashSession).where(
        CashSession.branch_id == data.branch_id, CashSession.status == "open").with_for_update())
    if existing is not None:
        raise HTTPException(status_code=409, detail="برای این شعبه صندوق باز وجود دارد.")
    previous = db.scalar(select(CashSession).where(
        CashSession.branch_id == data.branch_id, CashSession.status == "closed")
        .order_by(CashSession.closed_at.desc()).limit(1))
    previous_counted = int(previous.counted_balance_toman or 0) if previous is not None else 0
    opening_difference = data.opening_balance_toman - previous_counted if previous is not None else 0
    prior_cash_before_open = current_cash_on_hand(data.branch_id, db) if previous is None else 0
    row = CashSession(branch_id=data.branch_id, opened_by=user.id,
                      opening_balance_toman=data.opening_balance_toman)
    db.add(row)
    db.flush()
    if previous is not None and opening_difference:
        stamp = row.opened_at or datetime.now(timezone.utc)
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=timezone.utc)
        if opening_difference > 0:
            journal_lines = [
                ("1000", "مازاد وجه نقد هنگام افتتاح شیفت", opening_difference, 0),
                ("4200", "درآمد مازاد صندوق", 0, opening_difference),
            ]
            memo = "مازاد افتتاحیه بین دو شیفت"
        else:
            shortage = abs(opening_difference)
            journal_lines = [
                ("5300", "کسری نقدی بین دو شیفت", shortage, 0),
                ("1000", "تعدیل وجه نقد افتتاحیه", 0, shortage),
            ]
            memo = "کسری افتتاحیه بین دو شیفت"
        post_source_journal(db, branch_id=row.branch_id,
            entry_date=stamp.astimezone(ZoneInfo("Asia/Tehran")).date(),
            description=f"{memo} شعبه #{row.branch_id}",
            created_by=user.id, source_key=f"cash-session-open:{row.id}",
            lines=journal_lines)
        db.add(AuditEvent(actor_user_id=user.id, action="cash_session_opening_variance"))
    if previous is None:
        opening_difference = data.opening_balance_toman - prior_cash_before_open
        if opening_difference:
            stamp = row.opened_at or datetime.now(timezone.utc)
            if stamp.tzinfo is None:
                stamp = stamp.replace(tzinfo=timezone.utc)
            if opening_difference > 0:
                journal_lines = [
                    ("1000", "تکمیل موجودی افتتاحیه صندوق", opening_difference, 0),
                    ("3000", "سرمایه افتتاحیه صندوق", 0, opening_difference),
                ]
                memo = "افزایش موجودی افتتاحیه"
            else:
                shortage = abs(opening_difference)
                journal_lines = [
                    ("5300", "کسری نقدی هنگام افتتاح صندوق", shortage, 0),
                    ("1000", "تعدیل موجودی افتتاحیه صندوق", 0, shortage),
                ]
                memo = "کسری افتتاحیه صندوق"
            post_source_journal(db, branch_id=row.branch_id,
                entry_date=stamp.astimezone(ZoneInfo("Asia/Tehran")).date(),
                description=f"{memo} شعبه #{row.branch_id}",
                created_by=user.id, source_key=f"cash-session-open:{row.id}",
                lines=journal_lines)
            db.add(AuditEvent(actor_user_id=user.id, action="cash_session_opening_adjustment"))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="برای این شعبه صندوق باز وجود دارد.")
    db.refresh(row)
    adjustment_type = "none"
    if opening_difference:
        if previous is None:
            adjustment_type = "opening_capital" if opening_difference > 0 else "opening_shortage"
        else:
            adjustment_type = "overage" if opening_difference > 0 else "shortage"
    return {"id": row.id, "branch_id": row.branch_id, "status": row.status,
            "opening_balance_toman": row.opening_balance_toman,
            "opening_adjustment_toman": opening_difference,
            "opening_adjustment_type": adjustment_type,
            "opened_at": row.opened_at.isoformat()}


@router.get("/cash-sessions")
def list_cash_sessions(branch_id: int = Query(ge=1, le=9),
                       limit: int = Query(default=30, ge=1, le=100),
                       user: User = Depends(current_user), db: Session = Depends(get_db)):
    cash_access(user, branch_id, db)
    rows = db.scalars(select(CashSession).where(CashSession.branch_id == branch_id)
                      .order_by(CashSession.opened_at.desc()).limit(limit)).all()
    return {"sessions": [{"id": x.id, "status": x.status,
                          "opening_balance_toman": x.opening_balance_toman,
                          "expected_balance_toman": x.expected_balance_toman,
                          "counted_balance_toman": x.counted_balance_toman,
                          "discrepancy_toman": x.discrepancy_toman,
                          "opened_at": x.opened_at.isoformat(),
                          "closed_at": x.closed_at.isoformat() if x.closed_at else None}
                         for x in rows]}


@router.post("/cash-sessions/{session_id}/close")
def close_cash_session(session_id: int, data: CloseSessionInput,
                       user: User = Depends(current_user), db: Session = Depends(get_db)):
    row = db.scalar(select(CashSession).where(CashSession.id == session_id).with_for_update())
    if row is None:
        raise HTTPException(status_code=404, detail="شیفت صندوق پیدا نشد.")
    cash_access(user, row.branch_id, db)
    if row.status != "open":
        raise HTTPException(status_code=409, detail="این شیفت صندوق قبلاً بسته شده است.")
    expected = session_expected_balance(row, db)
    row.expected_balance_toman = expected
    row.counted_balance_toman = data.counted_balance_toman
    row.discrepancy_toman = data.counted_balance_toman - expected
    row.closed_by = user.id
    row.closed_at = datetime.now(timezone.utc)
    row.status = "closed"
    if row.discrepancy_toman:
        stamp = row.closed_at
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=timezone.utc)
        journal_date = stamp.astimezone(ZoneInfo("Asia/Tehran")).date()
        variance = abs(row.discrepancy_toman)
        if row.discrepancy_toman > 0:
            lines = [
                ("1000", "کسری/اضافه صندوق؛ وجه شمارش‌شده بیشتر است", variance, 0),
                ("4200", "اضافه صندوق", 0, variance),
            ]
        else:
            lines = [
                ("5300", "کسری صندوق", variance, 0),
                ("1000", "کسری صندوق؛ وجه شمارش‌شده کمتر است", 0, variance),
            ]
        post_source_journal(db, branch_id=row.branch_id, entry_date=journal_date,
            description=f"تسویه اختلاف صندوق شیفت #{row.id}", created_by=user.id,
            source_key=f"cash-session-close:{row.id}", lines=lines)
    db.commit()
    return {"id": row.id, "status": row.status, "expected_balance_toman": expected,
            "counted_balance_toman": row.counted_balance_toman,
            "discrepancy_toman": row.discrepancy_toman,
            "closed_at": row.closed_at.isoformat()}
