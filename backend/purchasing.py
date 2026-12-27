from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from typing import List

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import Date, DateTime, ForeignKey, Integer, String, UniqueConstraint, select, func
from sqlalchemy.orm import Mapped, Session, mapped_column

from auth import AuditEvent, Base, User, current_user, get_db
from accounting import post_source_journal
from business import InventoryItem, InventoryMovement, require_branch, require_open_cash_session

router = APIRouter(prefix="/v1", tags=["purchasing"])


class Supplier(Base):
    __tablename__ = "suppliers"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(160), unique=True, index=True)
    phone: Mapped[str] = mapped_column(String(40), default="")
    notes: Mapped[str] = mapped_column(String(500), default="")
    is_active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class Purchase(Base):
    __tablename__ = "purchases"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    supplier_id: Mapped[int] = mapped_column(ForeignKey("suppliers.id"), index=True)
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    status: Mapped[str] = mapped_column(String(16), default="draft")
    total_toman: Mapped[int] = mapped_column(Integer, default=0)
    notes: Mapped[str] = mapped_column(String(500), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class PurchaseDueDate(Base):
    __tablename__ = "purchase_due_dates"
    __table_args__ = (UniqueConstraint("purchase_id", name="uq_purchase_due_date"),)
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    purchase_id: Mapped[int] = mapped_column(ForeignKey("purchases.id"), index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    due_date: Mapped[date] = mapped_column(Date, index=True)
    note: Mapped[str] = mapped_column(String(500), default="")
    updated_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class PurchaseReturn(Base):
    __tablename__ = "purchase_returns"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    purchase_id: Mapped[int] = mapped_column(ForeignKey("purchases.id"), index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    supplier_id: Mapped[int] = mapped_column(ForeignKey("suppliers.id"), index=True)
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    total_toman: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(String(500), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class PurchaseReturnLine(Base):
    __tablename__ = "purchase_return_lines"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    return_id: Mapped[int] = mapped_column(ForeignKey("purchase_returns.id"), index=True)
    purchase_line_id: Mapped[int] = mapped_column(ForeignKey("purchase_lines.id"), index=True)
    item_name: Mapped[str] = mapped_column(String(120))
    quantity: Mapped[int] = mapped_column(Integer)
    unit_cost_toman: Mapped[int] = mapped_column(Integer)
    line_total_toman: Mapped[int] = mapped_column(Integer)


class SupplierPayment(Base):
    __tablename__ = "supplier_payments"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    supplier_id: Mapped[int] = mapped_column(ForeignKey("suppliers.id"), index=True)
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    amount_toman: Mapped[int] = mapped_column(Integer)
    payment_method: Mapped[str] = mapped_column(String(12))
    memo: Mapped[str] = mapped_column(String(500), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))



class PurchaseLine(Base):
    __tablename__ = "purchase_lines"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    purchase_id: Mapped[int] = mapped_column(ForeignKey("purchases.id"), index=True)
    item_name: Mapped[str] = mapped_column(String(120))
    unit: Mapped[str] = mapped_column(String(24), default="عدد")
    quantity: Mapped[int] = mapped_column(Integer)
    unit_cost_toman: Mapped[int] = mapped_column(Integer)
    line_total_toman: Mapped[int] = mapped_column(Integer)


class SupplierInput(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    phone: str = Field(default="", max_length=40)
    notes: str = Field(default="", max_length=500)


class PurchaseLineInput(BaseModel):
    item_name: str = Field(min_length=2, max_length=120)
    unit: str = Field(default="عدد", min_length=1, max_length=24)
    quantity: int = Field(gt=0, le=1_000_000)
    unit_cost_toman: int = Field(ge=0, le=1_000_000_000)


class PurchaseDueDateInput(BaseModel):
    due_date: date
    note: str = Field(default="", max_length=500)


class PurchaseReturnLineInput(BaseModel):
    purchase_line_id: int = Field(gt=0)
    quantity: int = Field(gt=0, le=1_000_000)


class PurchaseReturnInput(BaseModel):
    reason: str = Field(default="", max_length=500)
    lines: List[PurchaseReturnLineInput] = Field(min_length=1, max_length=100)


class SupplierPaymentInput(BaseModel):
    branch_id: int = Field(ge=1, le=9)
    amount_toman: int = Field(gt=0, le=1_000_000_000_000)
    payment_method: str = Field(pattern="^(cash|card)$")
    memo: str = Field(default="", max_length=500)



class PurchaseInput(BaseModel):
    branch_id: int = Field(ge=1, le=9)
    supplier_id: int = Field(gt=0)
    notes: str = Field(default="", max_length=500)
    due_date: date | None = None
    due_note: str = Field(default="", max_length=500)
    lines: List[PurchaseLineInput] = Field(min_length=1, max_length=100)


def purchasing_access(user: User, branch_id: int, db: Session):
    require_branch(user, branch_id, db)
    if user.role not in {"owner", "branch_manager", "accountant", "warehouse"}:
        raise HTTPException(status_code=403, detail="دسترسی به خرید برای نقش شما مجاز نیست.")


@router.get("/suppliers")
def list_suppliers(user: User = Depends(current_user), db: Session = Depends(get_db)):
    if user.role not in {"owner", "branch_manager", "accountant", "warehouse"}:
        raise HTTPException(status_code=403, detail="دسترسی به تأمین‌کنندگان مجاز نیست.")
    rows = db.scalars(select(Supplier).order_by(Supplier.name)).all()
    return {"suppliers": [{"id": x.id, "name": x.name, "phone": x.phone,
                           "notes": x.notes, "is_active": x.is_active} for x in rows]}


@router.post("/suppliers", status_code=201)
def create_supplier(data: SupplierInput, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if user.role not in {"owner", "branch_manager", "accountant"}:
        raise HTTPException(status_code=403, detail="ایجاد تأمین‌کننده برای نقش شما مجاز نیست.")
    name = data.name.strip()
    if db.scalar(select(Supplier).where(Supplier.name == name)):
        raise HTTPException(status_code=409, detail="این تأمین‌کننده قبلاً ثبت شده است.")
    row = Supplier(name=name, phone=data.phone.strip(), notes=data.notes.strip())
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"id": row.id, "name": row.name, "phone": row.phone, "is_active": row.is_active}


@router.get("/suppliers/{supplier_id}/balance")
def supplier_balance(supplier_id: int, branch_id: int = Query(ge=1, le=9),
                     user: User = Depends(current_user), db: Session = Depends(get_db)):
    purchasing_access(user, branch_id, db)
    supplier = db.get(Supplier, supplier_id)
    if supplier is None:
        raise HTTPException(status_code=404, detail="تأمین‌کننده پیدا نشد.")
    purchases = int(db.scalar(select(func.coalesce(func.sum(Purchase.total_toman), 0)).where(
        Purchase.branch_id == branch_id, Purchase.supplier_id == supplier_id,
        Purchase.status == "received")) or 0)
    returns = int(db.scalar(select(func.coalesce(func.sum(PurchaseReturn.total_toman), 0)).where(
        PurchaseReturn.branch_id == branch_id, PurchaseReturn.supplier_id == supplier_id)) or 0)
    payments = int(db.scalar(select(func.coalesce(func.sum(SupplierPayment.amount_toman), 0)).where(
        SupplierPayment.branch_id == branch_id, SupplierPayment.supplier_id == supplier_id)) or 0)
    net_balance = purchases - returns - payments
    return {"supplier_id": supplier_id, "supplier_name": supplier.name,
            "branch_id": branch_id, "received_purchases_toman": purchases,
            "returns_toman": returns, "payments_toman": payments,
            "balance_due_toman": max(0, net_balance),
            "supplier_credit_toman": max(0, -net_balance)}


@router.post("/suppliers/{supplier_id}/payments", status_code=201)
def pay_supplier(supplier_id: int, data: SupplierPaymentInput,
                 user: User = Depends(current_user), db: Session = Depends(get_db)):
    purchasing_access(user, data.branch_id, db)
    if user.role not in {"owner", "branch_manager", "accountant"}:
        raise HTTPException(status_code=403, detail="ثبت تسویه تأمین‌کننده برای نقش شما مجاز نیست.")
    supplier = db.scalar(select(Supplier).where(Supplier.id == supplier_id).with_for_update())
    if supplier is None:
        raise HTTPException(status_code=404, detail="تأمین‌کننده پیدا نشد.")
    purchased = int(db.scalar(select(func.coalesce(func.sum(Purchase.total_toman), 0)).where(
        Purchase.branch_id == data.branch_id, Purchase.supplier_id == supplier_id,
        Purchase.status == "received")) or 0)
    returned = int(db.scalar(select(func.coalesce(func.sum(PurchaseReturn.total_toman), 0)).where(
        PurchaseReturn.branch_id == data.branch_id, PurchaseReturn.supplier_id == supplier_id)) or 0)
    paid = int(db.scalar(select(func.coalesce(func.sum(SupplierPayment.amount_toman), 0)).where(
        SupplierPayment.branch_id == data.branch_id, SupplierPayment.supplier_id == supplier_id)) or 0)
    balance = purchased - returned - paid
    if data.amount_toman > balance:
        raise HTTPException(status_code=409, detail="مبلغ پرداخت از بدهی ثبت‌شده به تأمین‌کننده بیشتر است.")
    if data.payment_method == "cash":
        require_open_cash_session(data.branch_id, db)
    if balance <= 0:
        raise HTTPException(status_code=409, detail="برای این تأمین‌کننده بدهی قابل پرداختی ثبت نشده است.")
    if data.payment_method == "cash" and data.amount_toman > current_cash_on_hand(data.branch_id, db):
        raise HTTPException(status_code=409, detail="موجودی نقدی صندوق برای این تسویه کافی نیست.")
    row = SupplierPayment(branch_id=data.branch_id, supplier_id=supplier_id,
                          created_by=user.id, amount_toman=data.amount_toman,
                          payment_method=data.payment_method, memo=data.memo.strip())
    db.add(row)
    db.flush()
    stamp = row.created_at
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    post_source_journal(db, branch_id=row.branch_id,
        entry_date=stamp.astimezone(ZoneInfo("Asia/Tehran")).date(),
        description=f"تسویه تأمین‌کننده {supplier.name} شماره {row.id}",
        created_by=user.id, source_key=f"supplier-payment:{row.id}", lines=[
            ("2000", "کاهش بدهی تأمین‌کننده", row.amount_toman, 0),
            ("1000" if row.payment_method == "cash" else "1010",
             "پرداخت به تأمین‌کننده", 0, row.amount_toman),
        ])
    db.commit()
    db.refresh(row)
    return {"id": row.id, "supplier_id": supplier_id, "branch_id": row.branch_id,
            "amount_toman": row.amount_toman, "payment_method": row.payment_method,
            "remaining_balance_toman": balance - row.amount_toman,
            "created_at": row.created_at.isoformat()}


@router.get("/suppliers/{supplier_id}/payments")
def supplier_payments(supplier_id: int, branch_id: int = Query(ge=1, le=9),
                      limit: int = Query(default=50, ge=1, le=200),
                      user: User = Depends(current_user), db: Session = Depends(get_db)):
    purchasing_access(user, branch_id, db)
    rows = db.scalars(select(SupplierPayment).where(
        SupplierPayment.branch_id == branch_id, SupplierPayment.supplier_id == supplier_id
    ).order_by(SupplierPayment.created_at.desc(), SupplierPayment.id.desc()).limit(limit)).all()
    return {"payments": [{"id": x.id, "amount_toman": x.amount_toman,
        "payment_method": x.payment_method, "memo": x.memo,
        "created_at": x.created_at.isoformat()} for x in rows]}


@router.post("/purchases", status_code=201)
def create_purchase(data: PurchaseInput, user: User = Depends(current_user), db: Session = Depends(get_db)):
    purchasing_access(user, data.branch_id, db)
    supplier = db.get(Supplier, data.supplier_id)
    if supplier is None or not supplier.is_active:
        raise HTTPException(status_code=404, detail="تأمین‌کننده فعال پیدا نشد.")
    normalized = []
    total = 0
    for line in data.lines:
        name, unit = line.item_name.strip(), line.unit.strip()
        line_total = line.quantity * line.unit_cost_toman
        if line_total > 1_000_000_000_000:
            raise HTTPException(status_code=422, detail="مبلغ ردیف خرید بیش از حد مجاز است.")
        total += line_total
        normalized.append((name, unit, line.quantity, line.unit_cost_toman, line_total))
    if total > 1_000_000_000_000:
        raise HTTPException(status_code=422, detail="مبلغ کل خرید بیش از حد مجاز است.")
    purchase = Purchase(branch_id=data.branch_id, supplier_id=data.supplier_id,
                        created_by=user.id, total_toman=total, notes=data.notes.strip())
    db.add(purchase)
    db.flush()
    for name, unit, quantity, unit_cost, line_total in normalized:
        db.add(PurchaseLine(purchase_id=purchase.id, item_name=name, unit=unit,
                            quantity=quantity, unit_cost_toman=unit_cost,
                            line_total_toman=line_total))
    if data.due_date is not None:
        db.add(PurchaseDueDate(purchase_id=purchase.id, branch_id=purchase.branch_id,
            due_date=data.due_date, note=data.due_note.strip(), updated_by=user.id))
    db.add(AuditEvent(actor_user_id=user.id, action="purchase_created"))
    db.commit()
    db.refresh(purchase)
    return {"id": purchase.id, "branch_id": purchase.branch_id,
            "supplier_id": purchase.supplier_id, "status": purchase.status,
            "total_toman": purchase.total_toman, "created_at": purchase.created_at.isoformat()}


@router.get("/purchases")
def list_purchases(branch_id: int = Query(ge=1, le=9),
                   limit: int = Query(default=50, ge=1, le=200),
                   user: User = Depends(current_user), db: Session = Depends(get_db)):
    purchasing_access(user, branch_id, db)
    rows = db.scalars(select(Purchase).where(Purchase.branch_id == branch_id)
                      .order_by(Purchase.created_at.desc(), Purchase.id.desc()).limit(limit)).all()
    result = []
    for purchase in rows:
        supplier = db.get(Supplier, purchase.supplier_id)
        due = db.scalar(select(PurchaseDueDate).where(PurchaseDueDate.purchase_id == purchase.id))
        result.append({"id": purchase.id, "supplier_name": supplier.name if supplier else "",
                       "status": purchase.status, "total_toman": purchase.total_toman,
                       "due_date": due.due_date.isoformat() if due else None,
                       "due_note": due.note if due else "",
                       "created_at": purchase.created_at.isoformat(),
                       "received_at": purchase.received_at.isoformat() if purchase.received_at else None})
    return {"purchases": result}


@router.put("/purchases/{purchase_id}/due-date")
def set_purchase_due_date(purchase_id: int, data: PurchaseDueDateInput,
                          user: User = Depends(current_user), db: Session = Depends(get_db)):
    purchase = db.get(Purchase, purchase_id)
    if purchase is None:
        raise HTTPException(status_code=404, detail="خرید پیدا نشد.")
    purchasing_access(user, purchase.branch_id, db)
    if user.role not in {"owner", "branch_manager", "accountant"}:
        raise HTTPException(status_code=403, detail="تنظیم سررسید خرید برای نقش شما مجاز نیست.")
    row = db.scalar(select(PurchaseDueDate).where(
        PurchaseDueDate.purchase_id == purchase_id).with_for_update())
    if row is None:
        row = PurchaseDueDate(purchase_id=purchase_id, branch_id=purchase.branch_id,
            due_date=data.due_date, note=data.note.strip(), updated_by=user.id)
        db.add(row)
    else:
        row.due_date = data.due_date
        row.note = data.note.strip()
        row.updated_by = user.id
        row.updated_at = datetime.now(timezone.utc)
    db.add(AuditEvent(actor_user_id=user.id, action="purchase_due_date_updated"))
    db.commit()
    return {"purchase_id": purchase_id, "due_date": row.due_date.isoformat(), "note": row.note}


@router.get("/purchases/due")
def list_due_purchases(branch_id: int = Query(ge=1, le=9),
                       through_date: date | None = None,
                       user: User = Depends(current_user), db: Session = Depends(get_db)):
    purchasing_access(user, branch_id, db)
    cutoff = through_date or (datetime.now(ZoneInfo("Asia/Tehran")).date() + timedelta(days=30))
    rows = db.execute(select(PurchaseDueDate, Purchase, Supplier.name).join(
        Purchase, Purchase.id == PurchaseDueDate.purchase_id).join(
        Supplier, Supplier.id == Purchase.supplier_id).where(
        PurchaseDueDate.branch_id == branch_id,
        Purchase.status == "received",
        PurchaseDueDate.due_date <= cutoff
    ).order_by(PurchaseDueDate.due_date, Purchase.id)).all()
    today = datetime.now(ZoneInfo("Asia/Tehran")).date()
    return {"branch_id": branch_id, "through_date": cutoff.isoformat(),
        "due_purchases": [{"purchase_id": purchase.id, "supplier_id": purchase.supplier_id,
            "supplier_name": supplier_name, "total_toman": purchase.total_toman,
            "due_date": due.due_date.isoformat(), "overdue": due.due_date < today,
            "note": due.note} for due, purchase, supplier_name in rows]}


@router.get("/purchases/{purchase_id}")
def get_purchase(purchase_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    purchase = db.get(Purchase, purchase_id)
    if purchase is None:
        raise HTTPException(status_code=404, detail="خرید پیدا نشد.")
    purchasing_access(user, purchase.branch_id, db)
    supplier = db.get(Supplier, purchase.supplier_id)
    lines = db.scalars(select(PurchaseLine).where(PurchaseLine.purchase_id == purchase.id)
                       .order_by(PurchaseLine.id)).all()
    due = db.scalar(select(PurchaseDueDate).where(PurchaseDueDate.purchase_id == purchase.id))
    return {"id": purchase.id, "branch_id": purchase.branch_id,
            "due_date": due.due_date.isoformat() if due else None,
            "due_note": due.note if due else "",
            "supplier_id": purchase.supplier_id, "supplier_name": supplier.name if supplier else "",
            "status": purchase.status, "total_toman": purchase.total_toman,
            "notes": purchase.notes,
            "lines": [{"id": x.id, "item_name": x.item_name, "unit": x.unit,
                       "quantity": x.quantity, "unit_cost_toman": x.unit_cost_toman,
                       "line_total_toman": x.line_total_toman} for x in lines]}


@router.post("/purchases/{purchase_id}/returns", status_code=201)
def return_purchase(purchase_id: int, data: PurchaseReturnInput,
                    user: User = Depends(current_user), db: Session = Depends(get_db)):
    purchase = db.scalar(select(Purchase).where(Purchase.id == purchase_id).with_for_update())
    if purchase is None:
        raise HTTPException(status_code=404, detail="خرید پیدا نشد.")
    purchasing_access(user, purchase.branch_id, db)
    if user.role not in {"owner", "branch_manager", "warehouse"}:
        raise HTTPException(status_code=403, detail="ثبت مرجوعی خرید برای نقش شما مجاز نیست.")
    if purchase.status != "received":
        raise HTTPException(status_code=409, detail="فقط خرید تحویل‌شده قابل مرجوعی است.")
    total = 0
    normalized = []
    requested_quantities: dict[int, int] = {}
    for requested in data.lines:
        requested_quantities[requested.purchase_line_id] = (
            requested_quantities.get(requested.purchase_line_id, 0) + requested.quantity
        )
    for purchase_line_id, requested_quantity in requested_quantities.items():
        purchase_line = db.get(PurchaseLine, purchase_line_id)
        if purchase_line is None or purchase_line.purchase_id != purchase.id:
            raise HTTPException(status_code=404, detail="ردیف خرید پیدا نشد.")
        already_returned = int(db.scalar(select(func.coalesce(func.sum(PurchaseReturnLine.quantity), 0))
            .join(PurchaseReturn, PurchaseReturn.id == PurchaseReturnLine.return_id)
            .where(PurchaseReturnLine.purchase_line_id == purchase_line.id)) or 0)
        if requested_quantity > purchase_line.quantity - already_returned:
            raise HTTPException(status_code=409, detail="تعداد مرجوعی از مقدار خریدِ مرجوع‌نشده بیشتر است.")
        item = db.scalar(select(InventoryItem).where(
            InventoryItem.branch_id == purchase.branch_id,
            InventoryItem.name == purchase_line.item_name).with_for_update())
        if item is None or item.quantity < requested_quantity:
            raise HTTPException(status_code=409, detail=f"موجودی کافی برای مرجوعی {purchase_line.item_name} نیست.")
        line_total = requested_quantity * purchase_line.unit_cost_toman
        total += line_total
        normalized.append((purchase_line, item, requested_quantity, line_total))
    if total <= 0:
        raise HTTPException(status_code=422, detail="مبلغ مرجوعی باید بیشتر از صفر باشد.")
    row = PurchaseReturn(purchase_id=purchase.id, branch_id=purchase.branch_id,
        supplier_id=purchase.supplier_id, created_by=user.id, total_toman=total,
        reason=data.reason.strip())
    db.add(row)
    db.flush()
    now = datetime.now(timezone.utc)
    for purchase_line, item, quantity, line_total in normalized:
        item.quantity -= quantity
        if item.quantity == 0:
            item.average_unit_cost_toman = 0
        item.updated_at = now
        db.add(PurchaseReturnLine(return_id=row.id, purchase_line_id=purchase_line.id,
            item_name=purchase_line.item_name, quantity=quantity,
            unit_cost_toman=purchase_line.unit_cost_toman, line_total_toman=line_total))
        db.add(InventoryMovement(item_id=item.id, branch_id=purchase.branch_id,
            created_by=user.id, movement_type="out", quantity=quantity,
            description=f"مرجوعی خرید شماره {purchase.id}"))
    stamp = row.created_at or now
    post_source_journal(db, branch_id=purchase.branch_id,
        entry_date=stamp.astimezone(ZoneInfo("Asia/Tehran")).date(),
        description=f"مرجوعی خرید شماره {purchase.id}", created_by=user.id,
        source_key=f"purchase-return:{row.id}", lines=[
            ("2000", "کاهش بدهی تأمین‌کننده بابت مرجوعی", total, 0),
            ("1100", "کاهش موجودی کالا", 0, total)])
    db.add(AuditEvent(actor_user_id=user.id, action="purchase_return_created"))
    db.commit()
    return {"id": row.id, "purchase_id": purchase.id, "total_toman": total,
        "reason": row.reason, "created_at": row.created_at.isoformat()}


@router.get("/purchases/{purchase_id}/returns")
def list_purchase_returns(purchase_id: int, user: User = Depends(current_user),
                          db: Session = Depends(get_db)):
    purchase = db.get(Purchase, purchase_id)
    if purchase is None:
        raise HTTPException(status_code=404, detail="خرید پیدا نشد.")
    purchasing_access(user, purchase.branch_id, db)
    rows = db.scalars(select(PurchaseReturn).where(
        PurchaseReturn.purchase_id == purchase_id).order_by(PurchaseReturn.created_at.desc())).all()
    result = []
    for row in rows:
        lines = db.scalars(select(PurchaseReturnLine).where(
            PurchaseReturnLine.return_id == row.id)).all()
        result.append({"id": row.id, "total_toman": row.total_toman, "reason": row.reason,
            "created_at": row.created_at.isoformat(),
            "lines": [{"purchase_line_id": x.purchase_line_id, "item_name": x.item_name, "quantity": x.quantity,
                "unit_cost_toman": x.unit_cost_toman, "line_total_toman": x.line_total_toman}
                for x in lines]})
    return {"returns": result}


@router.post("/purchases/{purchase_id}/receive")
def receive_purchase(purchase_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    purchase = db.scalar(select(Purchase).where(Purchase.id == purchase_id).with_for_update())
    if purchase is None:
        raise HTTPException(status_code=404, detail="خرید پیدا نشد.")
    purchasing_access(user, purchase.branch_id, db)
    if user.role not in {"owner", "branch_manager", "warehouse"}:
        raise HTTPException(status_code=403, detail="تحویل خرید برای نقش شما مجاز نیست.")
    if purchase.status != "draft":
        raise HTTPException(status_code=409, detail="این خرید قبلاً تحویل یا نهایی شده است.")
    lines = db.scalars(select(PurchaseLine).where(PurchaseLine.purchase_id == purchase.id)).all()
    if not lines:
        raise HTTPException(status_code=409, detail="خرید بدون ردیف قابل تحویل نیست.")
    for line in lines:
        item = db.scalar(select(InventoryItem).where(
            InventoryItem.branch_id == purchase.branch_id,
            InventoryItem.name == line.item_name).with_for_update())
        if item is None:
            item = InventoryItem(branch_id=purchase.branch_id, name=line.item_name,
                                 unit=line.unit, quantity=0)
            db.add(item)
            db.flush()
        if item.unit != line.unit:
            raise HTTPException(status_code=409, detail=f"واحد کالای {line.item_name} با انبار متفاوت است.")
        previous_value = item.quantity * item.average_unit_cost_toman
        incoming_value = line.quantity * line.unit_cost_toman
        item.quantity += line.quantity
        item.average_unit_cost_toman = (previous_value + incoming_value) // item.quantity if item.quantity else 0
        item.updated_at = datetime.now(timezone.utc)
        db.add(InventoryMovement(item_id=item.id, branch_id=purchase.branch_id,
                                 created_by=user.id, movement_type="in",
                                 quantity=line.quantity,
                                 description=f"دریافت خرید شماره {purchase.id}"))
    purchase.status = "received"
    purchase.received_at = datetime.now(timezone.utc)
    if purchase.total_toman > 0:
        journal_date = purchase.received_at.astimezone(ZoneInfo("Asia/Tehran")).date()
        post_source_journal(db, branch_id=purchase.branch_id, entry_date=journal_date,
            description=f"ثبت خودکار خرید شماره {purchase.id}", created_by=user.id,
            source_key=f"purchase:{purchase.id}", lines=[
                ("1100", "افزایش موجودی کالا", purchase.total_toman, 0),
                ("2000", "بدهی به تأمین‌کننده", 0, purchase.total_toman),
            ])
    db.commit()
    return {"id": purchase.id, "status": purchase.status,
            "total_toman": purchase.total_toman, "received_at": purchase.received_at.isoformat()}
