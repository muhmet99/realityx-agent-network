from datetime import date, datetime, time, timedelta, timezone
import json
from zoneinfo import ZoneInfo
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import Date, DateTime, ForeignKey, Integer, String, UniqueConstraint, select, func
from sqlalchemy.orm import Mapped, Session, mapped_column
from sqlalchemy.exc import IntegrityError

from auth import AuditEvent, Base, Branch, User, current_user, get_db


router = APIRouter(prefix="/v1/accounting", tags=["double-entry-accounting"])


class LedgerAccount(Base):
    __tablename__ = "ledger_accounts"
    code: Mapped[str] = mapped_column(String(20), primary_key=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    account_type: Mapped[str] = mapped_column(String(20), nullable=False)
    normal_side: Mapped[str] = mapped_column(String(6), nullable=False)
    enabled: Mapped[bool] = mapped_column(default=True)


class JournalEntry(Base):
    __tablename__ = "journal_entries"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    entry_date: Mapped[date] = mapped_column(Date, index=True)
    description: Mapped[str] = mapped_column(String(500))
    reference: Mapped[str] = mapped_column(String(80), default="")
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class JournalLine(Base):
    __tablename__ = "journal_lines"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    entry_id: Mapped[int] = mapped_column(ForeignKey("journal_entries.id", ondelete="RESTRICT"), index=True)
    account_code: Mapped[str] = mapped_column(ForeignKey("ledger_accounts.code"))
    description: Mapped[str] = mapped_column(String(250), default="")
    debit_toman: Mapped[int] = mapped_column(Integer, default=0)
    credit_toman: Mapped[int] = mapped_column(Integer, default=0)


class JournalReversalLink(Base):
    __tablename__ = "journal_reversal_links"
    __table_args__ = (
        UniqueConstraint("original_journal_id", name="uq_journal_reversal_original"),
        UniqueConstraint("reversal_journal_id", name="uq_journal_reversal_entry"),
    )
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    original_journal_id: Mapped[int] = mapped_column(ForeignKey("journal_entries.id"), nullable=False)
    reversal_journal_id: Mapped[int] = mapped_column(ForeignKey("journal_entries.id"), nullable=False)
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class JournalCorrectionRequest(Base):
    __tablename__ = "journal_correction_requests"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    original_journal_id: Mapped[int] = mapped_column(ForeignKey("journal_entries.id"), index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    requested_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    reason: Mapped[str] = mapped_column(String(500))
    replacement_date: Mapped[date] = mapped_column(Date)
    description: Mapped[str] = mapped_column(String(500))
    reference: Mapped[str] = mapped_column(String(80), default="")
    lines_json: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)
    reviewed_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class BankReconciliation(Base):
    __tablename__ = "bank_reconciliations"
    __table_args__ = (UniqueConstraint("branch_id", "terminal_code", "start_date", "end_date",
                                       name="uq_bank_reconciliation_period"),)
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    terminal_code: Mapped[str] = mapped_column(String(80), nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    expected_toman: Mapped[int] = mapped_column(Integer, nullable=False)
    statement_toman: Mapped[int] = mapped_column(Integer, nullable=False)
    reference: Mapped[str] = mapped_column(String(120), default="")
    note: Mapped[str] = mapped_column(String(500), default="")
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class AccountingPeriodClose(Base):
    __tablename__ = "accounting_period_closes"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    closed_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    closed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    note: Mapped[str] = mapped_column(String(500), default="")


def ensure_period_open(db: Session, branch_id: int, entry_date: date):
    closed = db.scalar(select(AccountingPeriodClose.id).where(
        AccountingPeriodClose.branch_id == branch_id,
        AccountingPeriodClose.start_date <= entry_date,
        AccountingPeriodClose.end_date >= entry_date,
    ).limit(1))
    if closed is not None:
        raise HTTPException(status_code=423, detail="این تاریخ در دوره مالی بسته‌شده قرار دارد.")


class JournalLineInput(BaseModel):
    account_code: str = Field(min_length=2, max_length=20)
    description: str = Field(default="", max_length=250)
    debit_toman: int = Field(default=0, ge=0, le=1_000_000_000_000)
    credit_toman: int = Field(default=0, ge=0, le=1_000_000_000_000)

    @model_validator(mode="after")
    def one_side_only(self):
        if (self.debit_toman > 0) == (self.credit_toman > 0):
            raise ValueError("هر ردیف باید فقط بدهکار یا فقط بستانکار باشد.")
        return self


class JournalInput(BaseModel):
    branch_id: int = Field(ge=1, le=9)
    entry_date: date
    description: str = Field(min_length=3, max_length=500)
    reference: str = Field(default="", max_length=80)
    lines: list[JournalLineInput] = Field(min_length=2, max_length=50)

    @model_validator(mode="after")
    def balanced(self):
        debit = sum(x.debit_toman for x in self.lines)
        credit = sum(x.credit_toman for x in self.lines)
        if debit <= 0 or debit != credit:
            raise ValueError("جمع بدهکار و بستانکار باید برابر و بیشتر از صفر باشد.")
        if len({x.account_code for x in self.lines}) == 0:
            raise ValueError("سرفصل حساب الزامی است.")
        return self

class JournalReversalInput(BaseModel):
    reversal_date: date
    reason: str = Field(min_length=3, max_length=250)


class JournalCorrectionRequestInput(BaseModel):
    replacement_date: date
    description: str = Field(min_length=3, max_length=500)
    reference: str = Field(default="", max_length=80)
    reason: str = Field(min_length=3, max_length=500)
    lines: list[JournalLineInput] = Field(min_length=2, max_length=50)

    @model_validator(mode="after")
    def balanced(self):
        debit = sum(line.debit_toman for line in self.lines)
        credit = sum(line.credit_toman for line in self.lines)
        if debit <= 0 or debit != credit:
            raise ValueError("جمع بدهکار و بستانکار اصلاحیه باید برابر و بیشتر از صفر باشد.")
        return self



def post_source_journal(db: Session, *, branch_id: int, entry_date: date, description: str,
                        created_by: str, source_key: str,
                        lines: list[tuple[str, str, int, int]]) -> JournalEntry:
    """Post a balanced journal for a source transaction in the caller's transaction."""
    ensure_period_open(db, branch_id, entry_date)
    existing = db.scalar(select(JournalEntry).where(JournalEntry.branch_id == branch_id, JournalEntry.reference == source_key))
    if existing is not None:
        return existing
    debit = sum(line[2] for line in lines)
    credit = sum(line[3] for line in lines)
    if debit <= 0 or debit != credit:
        raise ValueError("Source journal must be balanced and non-zero.")
    codes = {line[0] for line in lines}
    accounts = {x.code for x in db.scalars(select(LedgerAccount).where(
        LedgerAccount.code.in_(codes), LedgerAccount.enabled.is_(True))).all()}
    if codes - accounts:
        raise ValueError("Required ledger account is missing or disabled.")
    entry = JournalEntry(branch_id=branch_id, entry_date=entry_date,
                         description=description[:500], reference=source_key[:80], created_by=created_by)
    db.add(entry)
    db.flush()
    for code, memo, debit_amount, credit_amount in lines:
        db.add(JournalLine(entry_id=entry.id, account_code=code,
                           description=memo[:250], debit_toman=debit_amount,
                           credit_toman=credit_amount))
    db.flush()
    return entry


def accounting_access(user: User, branch_id: int, db: Session):
    from business import require_branch
    require_branch(user, branch_id, db)
    if user.role not in {"owner", "branch_manager", "accountant"}:
        raise HTTPException(status_code=403, detail="دسترسی به حسابداری برای نقش شما مجاز نیست.")


def seed_chart_of_accounts(db: Session):
    defaults = [
        ("1000", "صندوق", "asset", "debit"),
        ("1010", "بانک و کارت‌خوان", "asset", "debit"),
        ("1100", "موجودی کالا", "asset", "debit"),
        ("2000", "بدهی به تأمین‌کنندگان", "liability", "credit"),
        ("3000", "سرمایه", "equity", "credit"),
        ("3100", "برداشت مالک", "equity", "debit"),
        ("4000", "درآمد خدمات", "income", "credit"),
        ("4200", "سایر درآمدها و اضافه صندوق", "income", "credit"),
        ("5000", "هزینه ملزومات", "expense", "debit"),
        ("5100", "هزینه تعمیرات", "expense", "debit"),
        ("5200", "سایر هزینه‌ها", "expense", "debit"),
        ("5300", "کسری و اضافه صندوق", "expense", "debit"),
    ]
    for code, name, kind, side in defaults:
        if db.get(LedgerAccount, code) is None:
            db.add(LedgerAccount(code=code, name=name, account_type=kind, normal_side=side))
    db.commit()


@router.get("/accounts")
def list_accounts(user: User = Depends(current_user), db: Session = Depends(get_db)):
    if user.role not in {"owner", "branch_manager", "accountant"}:
        raise HTTPException(status_code=403, detail="دسترسی به سرفصل‌ها مجاز نیست.")
    rows = db.scalars(select(LedgerAccount).where(LedgerAccount.enabled.is_(True)).order_by(LedgerAccount.code)).all()
    return {"accounts": [{"code": x.code, "name": x.name, "type": x.account_type, "normal_side": x.normal_side} for x in rows]}


@router.post("/journals", status_code=201)
def create_journal(data: JournalInput, user: User = Depends(current_user), db: Session = Depends(get_db)):
    accounting_access(user, data.branch_id, db)
    ensure_period_open(db, data.branch_id, data.entry_date)
    accounts = {x.code: x for x in db.scalars(select(LedgerAccount).where(
        LedgerAccount.code.in_([line.account_code for line in data.lines]),
        LedgerAccount.enabled.is_(True))).all()}
    missing = sorted({line.account_code for line in data.lines} - set(accounts))
    if missing:
        raise HTTPException(status_code=422, detail={"message": "سرفصل حساب نامعتبر است.", "account_codes": missing})
    entry = JournalEntry(branch_id=data.branch_id, entry_date=data.entry_date,
                         description=data.description.strip(), reference=data.reference.strip(),
                         created_by=user.id)
    db.add(entry)
    db.flush()
    for line in data.lines:
        db.add(JournalLine(entry_id=entry.id, account_code=line.account_code,
                           description=line.description.strip(), debit_toman=line.debit_toman,
                           credit_toman=line.credit_toman))
    db.add(AuditEvent(actor_user_id=user.id, action="manual_journal_created"))
    db.commit()
    return {"id": entry.id, "branch_id": entry.branch_id, "entry_date": entry.entry_date.isoformat(),
            "description": entry.description, "reference": entry.reference,
            "total_debit_toman": sum(x.debit_toman for x in data.lines),
            "total_credit_toman": sum(x.credit_toman for x in data.lines), "status": "posted"}


@router.get("/journals")
def list_journals(branch_id: int = Query(ge=1, le=9), limit: int = Query(default=50, ge=1, le=200),
                  user: User = Depends(current_user), db: Session = Depends(get_db)):
    accounting_access(user, branch_id, db)
    entries = db.scalars(select(JournalEntry).where(JournalEntry.branch_id == branch_id)
                         .order_by(JournalEntry.entry_date.desc(), JournalEntry.id.desc()).limit(limit)).all()
    result = []
    for entry in entries:
        lines = db.scalars(select(JournalLine).where(JournalLine.entry_id == entry.id).order_by(JournalLine.id)).all()
        result.append({"id": entry.id, "entry_date": entry.entry_date.isoformat(),
                       "description": entry.description, "reference": entry.reference,
                       "lines": [{"account_code": x.account_code, "description": x.description,
                                  "debit_toman": x.debit_toman, "credit_toman": x.credit_toman} for x in lines]})
    return {"branch_id": branch_id, "journals": result}


@router.post("/journals/{journal_id}/reverse", status_code=201)
def reverse_journal(journal_id: int, data: JournalReversalInput,
                    user: User = Depends(current_user), db: Session = Depends(get_db)):
    original = db.scalar(select(JournalEntry).where(JournalEntry.id == journal_id).with_for_update())
    if original is None:
        raise HTTPException(status_code=404, detail="سند حسابداری پیدا نشد.")
    accounting_access(user, original.branch_id, db)
    ensure_period_open(db, original.branch_id, data.reversal_date)
    if original.reference.startswith("REV-"):
        raise HTTPException(status_code=409, detail="سند برگشت را نمی‌توان دوباره برگشت زد.")
    reversal_reference = f"REV-{original.id}"
    existing_link = db.scalar(select(JournalReversalLink.id).where(
        JournalReversalLink.original_journal_id == original.id))
    existing = db.scalar(select(JournalEntry).where(
        JournalEntry.branch_id == original.branch_id,
        JournalEntry.reference == reversal_reference,
    ))
    if existing is not None or existing_link is not None:
        raise HTTPException(status_code=409, detail="این سند قبلاً برگشت داده شده است.")
    original_lines = db.scalars(select(JournalLine).where(
        JournalLine.entry_id == original.id).order_by(JournalLine.id)).all()
    if len(original_lines) < 2:
        raise HTTPException(status_code=409, detail="ردیف‌های سند برای برگشت معتبر نیستند.")

    reversal = JournalEntry(
        branch_id=original.branch_id,
        entry_date=data.reversal_date,
        description=f"برگشت سند {original.id}: {data.reason.strip()}",
        reference=reversal_reference,
        created_by=user.id,
    )
    db.add(reversal)
    db.flush()
    for line in original_lines:
        db.add(JournalLine(
            entry_id=reversal.id,
            account_code=line.account_code,
            description=f"برگشت: {line.description}"[:250],
            debit_toman=line.credit_toman,
            credit_toman=line.debit_toman,
        ))
    db.add(JournalReversalLink(original_journal_id=original.id,
        reversal_journal_id=reversal.id, created_by=user.id))
    db.add(AuditEvent(actor_user_id=user.id, action="journal_reversed"))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="برگشت این سند هم‌زمان توسط کاربر دیگری ثبت شده است.")
    return {
        "id": reversal.id,
        "original_journal_id": original.id,
        "branch_id": reversal.branch_id,
        "entry_date": reversal.entry_date.isoformat(),
        "reference": reversal.reference,
        "status": "posted",
        "total_debit_toman": sum(line.credit_toman for line in original_lines),
        "total_credit_toman": sum(line.debit_toman for line in original_lines),
    }


class BankReconciliationInput(BaseModel):
    branch_id: int = Field(ge=1, le=9)
    terminal_code: str = Field(min_length=2, max_length=80)
    start_date: date
    end_date: date
    statement_toman: int = Field(ge=0, le=1_000_000_000_000)
    reference: str = Field(default="", max_length=120)
    note: str = Field(default="", max_length=500)


@router.post("/bank-reconciliations", status_code=201)
def create_bank_reconciliation(data: BankReconciliationInput,
                               user: User = Depends(current_user), db: Session = Depends(get_db)):
    accounting_access(user, data.branch_id, db)
    if user.role not in {"owner", "accountant"}:
        raise HTTPException(status_code=403, detail="فقط مالک یا حسابدار مجاز به تطبیق کارت‌خوان است.")
    if data.end_date < data.start_date or (data.end_date - data.start_date).days > 93:
        raise HTTPException(status_code=422, detail="بازه تطبیق باید معتبر و حداکثر ۹۳ روز باشد.")
    from business import Sale
    tehran = ZoneInfo("Asia/Tehran")
    start_at = datetime.combine(data.start_date, time.min, tzinfo=tehran).astimezone(timezone.utc)
    end_at = datetime.combine(data.end_date + timedelta(days=1),
                              time.min, tzinfo=tehran).astimezone(timezone.utc)
    expected = int(db.scalar(select(func.coalesce(func.sum(Sale.amount_toman), 0)).where(
        Sale.branch_id == data.branch_id,
        Sale.payment_method == "card",
        Sale.created_at >= start_at,
        Sale.created_at < end_at,
    )) or 0)
    duplicate = db.scalar(select(BankReconciliation.id).where(
        BankReconciliation.branch_id == data.branch_id,
        BankReconciliation.terminal_code == data.terminal_code.strip(),
        BankReconciliation.start_date == data.start_date,
        BankReconciliation.end_date == data.end_date,
    ).limit(1))
    if duplicate is not None:
        raise HTTPException(status_code=409, detail="برای این پایانه و بازه قبلاً تطبیق ثبت شده است.")
    row = BankReconciliation(
        branch_id=data.branch_id, terminal_code=data.terminal_code.strip(),
        start_date=data.start_date, end_date=data.end_date, expected_toman=expected,
        statement_toman=data.statement_toman, reference=data.reference.strip(),
        note=data.note.strip(), created_by=user.id,
    )
    db.add(row)
    db.add(AuditEvent(actor_user_id=user.id, action="bank_reconciliation_created"))
    db.commit()
    return {"id": row.id, "branch_id": row.branch_id, "terminal_code": row.terminal_code,
            "start_date": row.start_date.isoformat(), "end_date": row.end_date.isoformat(),
            "expected_toman": row.expected_toman, "statement_toman": row.statement_toman,
            "difference_toman": row.statement_toman - row.expected_toman,
            "status": "matched" if row.statement_toman == row.expected_toman else "difference"}


@router.get("/bank-reconciliations")
def list_bank_reconciliations(branch_id: int = Query(ge=1, le=9),
                              user: User = Depends(current_user), db: Session = Depends(get_db)):
    accounting_access(user, branch_id, db)
    rows = db.scalars(select(BankReconciliation).where(
        BankReconciliation.branch_id == branch_id
    ).order_by(BankReconciliation.end_date.desc(), BankReconciliation.id.desc()).limit(100)).all()
    return {"branch_id": branch_id, "reconciliations": [{
        "id": row.id, "terminal_code": row.terminal_code,
        "start_date": row.start_date.isoformat(), "end_date": row.end_date.isoformat(),
        "expected_toman": row.expected_toman, "statement_toman": row.statement_toman,
        "difference_toman": row.statement_toman - row.expected_toman,
        "reference": row.reference, "note": row.note, "created_at": row.created_at.isoformat(),
    } for row in rows]}


@router.get("/period-closes")
def list_period_closes(branch_id: int = Query(ge=1, le=9),
                       user: User = Depends(current_user), db: Session = Depends(get_db)):
    accounting_access(user, branch_id, db)
    rows = db.scalars(select(AccountingPeriodClose).where(
        AccountingPeriodClose.branch_id == branch_id
    ).order_by(AccountingPeriodClose.start_date.desc())).all()
    return {"branch_id": branch_id, "periods": [{
        "id": row.id, "start_date": row.start_date.isoformat(),
        "end_date": row.end_date.isoformat(), "closed_at": row.closed_at.isoformat(),
        "closed_by": row.closed_by, "note": row.note,
    } for row in rows]}


class PeriodCloseInput(BaseModel):
    branch_id: int = Field(ge=1, le=9)
    start_date: date
    end_date: date
    note: str = Field(default="", max_length=500)


@router.post("/period-closes", status_code=201)
def close_accounting_period(data: PeriodCloseInput,
                            user: User = Depends(current_user), db: Session = Depends(get_db)):
    accounting_access(user, data.branch_id, db)
    if user.role not in {"owner", "accountant"}:
        raise HTTPException(status_code=403, detail="فقط مالک یا حسابدار مجاز به بستن دوره مالی است.")
    if data.end_date < data.start_date:
        raise HTTPException(status_code=422, detail="تاریخ پایان نمی‌تواند قبل از شروع باشد.")
    overlap = db.scalar(select(AccountingPeriodClose.id).where(
        AccountingPeriodClose.branch_id == data.branch_id,
        AccountingPeriodClose.start_date <= data.end_date,
        AccountingPeriodClose.end_date >= data.start_date,
    ).limit(1))
    if overlap is not None:
        raise HTTPException(status_code=409, detail="این بازه با یک دوره بسته‌شده هم‌پوشانی دارد.")
    totals = db.execute(select(
        func.coalesce(func.sum(JournalLine.debit_toman), 0),
        func.coalesce(func.sum(JournalLine.credit_toman), 0),
    ).join(JournalEntry, JournalEntry.id == JournalLine.entry_id).where(
        JournalEntry.branch_id == data.branch_id,
        JournalEntry.entry_date >= data.start_date,
        JournalEntry.entry_date <= data.end_date,
    )).one()
    debit_total, credit_total = int(totals[0]), int(totals[1])
    if debit_total != credit_total:
        raise HTTPException(status_code=409, detail="تراز دوره متوازن نیست؛ بستن دوره انجام نشد.")
    row = AccountingPeriodClose(
        branch_id=data.branch_id, start_date=data.start_date, end_date=data.end_date,
        closed_by=user.id, note=data.note.strip(),
    )
    db.add(row)
    db.add(AuditEvent(actor_user_id=user.id, action="accounting_period_closed"))
    db.commit()
    return {"id": row.id, "branch_id": row.branch_id,
            "start_date": row.start_date.isoformat(), "end_date": row.end_date.isoformat(),
            "total_debit_toman": debit_total, "total_credit_toman": credit_total,
            "status": "closed"}


@router.get("/trial-balance")
def trial_balance(branch_id: int = Query(ge=1, le=9), start_date: date | None = None,
                  end_date: date | None = None, user: User = Depends(current_user),
                  db: Session = Depends(get_db)):
    accounting_access(user, branch_id, db)
    if start_date and end_date and end_date < start_date:
        raise HTTPException(status_code=400, detail="تاریخ پایان قبل از تاریخ شروع است.")
    if start_date and end_date and (end_date - start_date).days > 3660:
        raise HTTPException(status_code=400, detail="بازه گزارش بیش از حد مجاز است.")
    journal_filters = [JournalEntry.branch_id == branch_id]
    if start_date:
        journal_filters.append(JournalEntry.entry_date >= start_date)
    if end_date:
        journal_filters.append(JournalEntry.entry_date <= end_date)
    totals = (select(
        JournalLine.account_code.label("account_code"),
        func.sum(JournalLine.debit_toman).label("debit"),
        func.sum(JournalLine.credit_toman).label("credit"),
    ).join(JournalEntry, JournalEntry.id == JournalLine.entry_id)
      .where(*journal_filters)
      .group_by(JournalLine.account_code)
      .subquery())
    query = (select(
        LedgerAccount.code, LedgerAccount.name, LedgerAccount.account_type,
        func.coalesce(totals.c.debit, 0).label("debit"),
        func.coalesce(totals.c.credit, 0).label("credit"),
    ).select_from(LedgerAccount)
      .outerjoin(totals, totals.c.account_code == LedgerAccount.code)
      .where(LedgerAccount.enabled.is_(True))
      .order_by(LedgerAccount.code))
    rows = db.execute(query).all()
    accounts = [{"code": code, "name": name, "type": kind, "debit_toman": int(debit or 0),
                 "credit_toman": int(credit or 0), "balance_toman": int(debit or 0) - int(credit or 0)}
                for code, name, kind, debit, credit in rows]
    debit_total = sum(x["debit_toman"] for x in accounts)
    credit_total = sum(x["credit_toman"] for x in accounts)
    return {"branch_id": branch_id, "start_date": start_date.isoformat() if start_date else None,
            "end_date": end_date.isoformat() if end_date else None, "accounts": accounts,
            "total_debit_toman": debit_total, "total_credit_toman": credit_total,
            "balanced": debit_total == credit_total}
