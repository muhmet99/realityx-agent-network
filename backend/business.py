from datetime import date, datetime, time, timedelta, timezone
import json
import re
from typing import Literal
from zoneinfo import ZoneInfo
from io import BytesIO

from fastapi.responses import StreamingResponse
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, select, func
from sqlalchemy.orm import Mapped, Session, mapped_column

from auth import AuditEvent, Base, Branch, User, current_user, get_db
from accounting import post_source_journal

router = APIRouter(prefix="/v1", tags=["branch-operations"])


class Sale(Base):
    __tablename__ = "sales"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    amount_toman: Mapped[int] = mapped_column(Integer)
    payment_method: Mapped[str] = mapped_column(String(12))
    description: Mapped[str] = mapped_column(String(500), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), index=True)


class ServiceCatalog(Base):
    __tablename__ = "service_catalog"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    branch_id: Mapped[int | None] = mapped_column(ForeignKey("branches.id"), nullable=True, index=True)
    title: Mapped[str] = mapped_column(String(120), index=True)
    unit: Mapped[str] = mapped_column(String(24), default="خدمت")
    price_toman: Mapped[int] = mapped_column(Integer)
    is_active: Mapped[bool] = mapped_column(default=True, index=True)
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class SaleOrder(Base):
    __tablename__ = "sale_orders"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    status: Mapped[str] = mapped_column(String(16), default="draft", index=True)
    total_toman: Mapped[int] = mapped_column(Integer, default=0)
    payment_method: Mapped[str | None] = mapped_column(String(12), nullable=True)
    description: Mapped[str] = mapped_column(String(500), default="")
    sale_id: Mapped[int | None] = mapped_column(ForeignKey("sales.id"), nullable=True, unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class AssistantCommand(Base):
    __tablename__ = "assistant_commands"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    intent: Mapped[str] = mapped_column(String(24))
    payload_json: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)
    result_ref: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class SaleOrderLine(Base):
    __tablename__ = "sale_order_lines"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("sale_orders.id"), index=True)
    service_id: Mapped[int | None] = mapped_column(ForeignKey("service_catalog.id"), nullable=True)
    title: Mapped[str] = mapped_column(String(120))
    quantity: Mapped[int] = mapped_column(Integer)
    unit_price_toman: Mapped[int] = mapped_column(Integer)
    line_total_toman: Mapped[int] = mapped_column(Integer)


class Expense(Base):
    __tablename__ = "expenses"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    amount_toman: Mapped[int] = mapped_column(Integer)
    payment_method: Mapped[str] = mapped_column(String(12))
    category: Mapped[str] = mapped_column(String(80))
    description: Mapped[str] = mapped_column(String(500), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), index=True)


class CashMovement(Base):
    __tablename__ = "cash_movements"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    movement_type: Mapped[str] = mapped_column(String(12))
    amount_toman: Mapped[int] = mapped_column(Integer)
    description: Mapped[str] = mapped_column(String(500), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), index=True)


class InventoryItem(Base):
    __tablename__ = "inventory_items"
    __table_args__ = (UniqueConstraint("branch_id", "name", name="uq_inventory_branch_name"),)
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    unit: Mapped[str] = mapped_column(String(24), default="عدد")
    quantity: Mapped[int] = mapped_column(Integer, default=0)
    average_unit_cost_toman: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class InventoryMinimumStock(Base):
    __tablename__ = "inventory_minimum_stock"
    __table_args__ = (UniqueConstraint("branch_id", "item_id", name="uq_inventory_minimum_item"),)
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("inventory_items.id"), index=True)
    minimum_quantity: Mapped[int] = mapped_column(Integer, default=0)
    updated_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class InventoryStocktake(Base):
    __tablename__ = "inventory_stocktakes"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    note: Mapped[str] = mapped_column(String(500), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class InventoryStocktakeLine(Base):
    __tablename__ = "inventory_stocktake_lines"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    stocktake_id: Mapped[int] = mapped_column(ForeignKey("inventory_stocktakes.id"), index=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("inventory_items.id"), index=True)
    item_name: Mapped[str] = mapped_column(String(120))
    system_quantity: Mapped[int] = mapped_column(Integer)
    counted_quantity: Mapped[int] = mapped_column(Integer)
    difference: Mapped[int] = mapped_column(Integer)


class InventoryMovement(Base):
    __tablename__ = "inventory_movements"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("inventory_items.id"), index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    movement_type: Mapped[str] = mapped_column(String(12))
    quantity: Mapped[int] = mapped_column(Integer)
    description: Mapped[str] = mapped_column(String(500), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), index=True)


class InventoryTransfer(Base):
    __tablename__ = "inventory_transfers"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    source_branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    target_branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    item_name: Mapped[str] = mapped_column(String(120))
    unit: Mapped[str] = mapped_column(String(24), default="عدد")
    quantity: Mapped[int] = mapped_column(Integer)
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    description: Mapped[str] = mapped_column(String(500), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))



class InventoryAdjustmentInput(BaseModel):
    branch_id: int = Field(ge=1, le=9)
    item_name: str = Field(min_length=2, max_length=120)
    unit: str = Field(default="عدد", min_length=1, max_length=24)
    movement_type: Literal["in", "out", "waste"]
    quantity: int = Field(gt=0, le=1_000_000)
    unit_cost_toman: int | None = Field(default=None, ge=0, le=1_000_000_000)
    description: str = Field(default="", max_length=500)


class InventoryMinimumStockInput(BaseModel):
    minimum_quantity: int = Field(ge=0, le=1_000_000)


class InventoryCountInput(BaseModel):
    item_id: int = Field(gt=0)
    counted_quantity: int = Field(ge=0, le=1_000_000)


class InventoryStocktakeInput(BaseModel):
    branch_id: int = Field(ge=1, le=9)
    note: str = Field(default="", max_length=500)
    items: list[InventoryCountInput] = Field(min_length=1, max_length=500)


class InventoryTransferInput(BaseModel):
    source_branch_id: int = Field(ge=1, le=9)
    target_branch_id: int = Field(ge=1, le=9)
    item_name: str = Field(min_length=2, max_length=120)
    unit: str = Field(default="عدد", min_length=1, max_length=24)
    quantity: int = Field(gt=0, le=1_000_000)
    description: str = Field(default="", max_length=500)



class SaleInput(BaseModel):
    branch_id: int = Field(ge=1, le=9)
    amount_toman: int = Field(gt=0, le=1_000_000_000_000)
    payment_method: Literal["cash", "card"]
    description: str = Field(default="", max_length=500)


class AssistantCommandPreviewInput(BaseModel):
    command_text: str = Field(min_length=5, max_length=1000)
    branch_id: int = Field(ge=1, le=9)


class ServiceInput(BaseModel):
    branch_id: int | None = Field(default=None, ge=1, le=9)
    title: str = Field(min_length=2, max_length=120)
    unit: str = Field(default="خدمت", min_length=1, max_length=24)
    price_toman: int = Field(ge=0, le=1_000_000_000_000)


class ServiceUpdateInput(BaseModel):
    title: str = Field(min_length=2, max_length=120)
    unit: str = Field(min_length=1, max_length=24)
    price_toman: int = Field(ge=0, le=1_000_000_000_000)
    is_active: bool = True


class OrderLineInput(BaseModel):
    service_id: int | None = None
    title: str | None = Field(default=None, min_length=2, max_length=120)
    quantity: int = Field(gt=0, le=100_000)
    unit_price_toman: int | None = Field(default=None, ge=0, le=1_000_000_000)


class SaleOrderInput(BaseModel):
    branch_id: int = Field(ge=1, le=9)
    lines: list[OrderLineInput] = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=500)


class SaleOrderUpdateInput(BaseModel):
    lines: list[OrderLineInput] = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=500)


class SaleOrderStatusInput(BaseModel):
    status: Literal["confirmed", "completed", "cancelled"]
    payment_method: Literal["cash", "card"] | None = None


class ExpenseInput(BaseModel):
    branch_id: int = Field(ge=1, le=9)
    amount_toman: int = Field(gt=0, le=1_000_000_000_000)
    payment_method: Literal["cash", "card"]
    category: str = Field(min_length=2, max_length=80)
    description: str = Field(default="", max_length=500)


class CashMovementInput(BaseModel):
    branch_id: int = Field(ge=1, le=9)
    movement_type: Literal["deposit", "withdrawal"]
    amount_toman: int = Field(gt=0, le=1_000_000_000_000)
    description: str = Field(default="", max_length=500)


def permitted_branch_ids(user: User) -> list[int] | None:
    if user.role == "owner":
        return None
    return [branch.id for branch in user.branches]


def require_branch(user: User, branch_id: int, db: Session) -> Branch:
    branch = db.get(Branch, branch_id)
    if branch is None:
        raise HTTPException(status_code=404, detail="شعبه پیدا نشد.")
    allowed = permitted_branch_ids(user)
    if allowed is not None and branch_id not in allowed:
        raise HTTPException(status_code=403, detail="به اطلاعات این شعبه دسترسی ندارید.")
    return branch


def _today_start() -> datetime:
    # Business-day boundaries follow Tehran local time, stored/queried in UTC.
    tehran_now = datetime.now(ZoneInfo("Asia/Tehran"))
    local_start = tehran_now.replace(hour=0, minute=0, second=0, microsecond=0)
    return local_start.astimezone(timezone.utc)


@router.get("/branches")
def list_branches(user: User = Depends(current_user), db: Session = Depends(get_db)):
    query = select(Branch).order_by(Branch.id)
    allowed = permitted_branch_ids(user)
    if allowed is not None:
        query = query.where(Branch.id.in_(allowed))
    branches = db.scalars(query).all()
    return {"branches": [{"id": b.id, "name": b.name} for b in branches]}


@router.post("/assistant/commands/preview", status_code=201)
def preview_assistant_command(data: AssistantCommandPreviewInput,
                              user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_branch(user, data.branch_id, db)
    normalized = data.command_text.translate(str.maketrans(
        "۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789"))
    intent_terms = [term for term in ("فروش", "هزینه") if term in normalized]
    if len(intent_terms) != 1:
        raise HTTPException(status_code=422, detail="فرمان باید دقیقاً شامل یکی از عملیات فروش یا ثبت هزینه باشد.")
    amount_match = re.search(r"(\d[\d,]*)\s*(میلیون|هزار)?\s*تومان", normalized)
    if not amount_match:
        raise HTTPException(status_code=422, detail="مبلغ را همراه با واحد تومان، هزار تومان یا میلیون تومان بیان کنید.")
    amount = int(amount_match.group(1).replace(",", ""))
    if amount_match.group(2) == "هزار":
        amount *= 1000
    elif amount_match.group(2) == "میلیون":
        amount *= 1_000_000
    if amount <= 0 or amount > 1_000_000_000_000:
        raise HTTPException(status_code=422, detail="مبلغ فرمان خارج از محدوده مجاز است.")
    if "کارتخوان" in normalized or "کارت‌خوان" in normalized or "کارت" in normalized:
        payment_method = "card"
    elif "نقد" in normalized:
        payment_method = "cash"
    else:
        raise HTTPException(status_code=422, detail="روش پرداخت را مشخص کنید: نقدی یا کارت‌خوان.")
    intent = intent_terms[0]
    if intent == "فروش":
        if user.role not in {"owner", "branch_manager"}:
            raise HTTPException(status_code=403, detail="فرمان صوتی ثبت مبلغ فروش فقط برای مدیر مجاز است؛ کارکنان باید از تعرفه‌های مصوب سفارش ثبت کنند.")
        payload = {"branch_id": data.branch_id, "amount_toman": amount,
            "payment_method": payment_method, "description": normalized[:500]}
        intent_code = "sale"
    else:
        if user.role not in {"owner", "branch_manager", "accountant"}:
            raise HTTPException(status_code=403, detail="ثبت هزینه برای نقش شما مجاز نیست.")
        category = "تعمیرات" if "تعمیر" in normalized else (
            "ملزومات" if any(word in normalized for word in ("کاغذ", "تونر", "ملزومات")) else "سایر هزینه‌ها")
        payload = {"branch_id": data.branch_id, "amount_toman": amount,
            "payment_method": payment_method, "category": category,
            "description": normalized[:500]}
        intent_code = "expense"
    command = AssistantCommand(user_id=user.id, branch_id=data.branch_id,
        intent=intent_code, payload_json=json.dumps(payload, ensure_ascii=False))
    db.add(command)
    db.commit()
    db.refresh(command)
    return {"id": command.id, "status": command.status, "intent": command.intent,
        "branch_id": command.branch_id, "amount_toman": amount,
        "payment_method": payment_method, "description": payload["description"],
        "confirmation_required": True}


@router.get("/assistant/commands")
def list_assistant_commands(limit: int = Query(default=30, ge=1, le=100),
                            user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(AssistantCommand).where(
        AssistantCommand.user_id == user.id).order_by(
        AssistantCommand.created_at.desc()).limit(limit)).all()
    now = datetime.now(timezone.utc)
    changed = False
    for row in rows:
        created = row.created_at
        if created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        if row.status == "pending" and now - created > timedelta(minutes=10):
            row.status = "expired"
            changed = True
    if changed:
        db.commit()
    return {"commands": [{"id": x.id, "intent": x.intent, "branch_id": x.branch_id,
        "status": x.status, "result_ref": x.result_ref,
        "created_at": x.created_at.isoformat()} for x in rows]}


@router.post("/assistant/commands/{command_id}/confirm")
def confirm_assistant_command(command_id: int, user: User = Depends(current_user),
                              db: Session = Depends(get_db)):
    command = db.scalar(select(AssistantCommand).where(
        AssistantCommand.id == command_id).with_for_update())
    if command is None:
        raise HTTPException(status_code=404, detail="فرمان پیدا نشد.")
    require_branch(user, command.branch_id, db)
    if command.user_id != user.id and user.role != "owner":
        raise HTTPException(status_code=403, detail="تأیید این فرمان برای شما مجاز نیست.")
    if command.status != "pending":
        raise HTTPException(status_code=409, detail="این فرمان قبلاً نهایی یا لغو شده است.")
    created_at = command.created_at
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=timezone.utc)
    if datetime.now(timezone.utc) - created_at > timedelta(minutes=10):
        command.status = "expired"
        db.commit()
        raise HTTPException(status_code=410, detail="مهلت تأیید فرمان تمام شده است؛ لطفاً فرمان را دوباره بگویید.")
    payload = json.loads(command.payload_json)
    if command.intent == "sale":
        if user.role not in {"owner", "branch_manager"}:
            raise HTTPException(status_code=403, detail="اجرای فرمان صوتی فروش فقط برای مدیر مجاز است.")
        if payload["payment_method"] == "cash":
            require_open_cash_session(command.branch_id, db)
        row = Sale(branch_id=command.branch_id, created_by=user.id,
            amount_toman=payload["amount_toman"], payment_method=payload["payment_method"],
            description=payload["description"])
        db.add(row)
        db.flush()
        payment_account = "1000" if row.payment_method == "cash" else "1010"
        stamp = row.created_at or datetime.now(timezone.utc)
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=timezone.utc)
        post_source_journal(db, branch_id=row.branch_id,
            entry_date=stamp.astimezone(ZoneInfo("Asia/Tehran")).date(),
            description=f"فروش ثبت‌شده با دستیار #{row.id}", created_by=user.id,
            source_key=f"sale:{row.id}", lines=[
                (payment_account, "دریافت وجه فروش", row.amount_toman, 0),
                ("4000", "درآمد خدمات", 0, row.amount_toman)])
        result_type = "sale"
    elif command.intent == "expense":
        if user.role not in {"owner", "branch_manager", "accountant"}:
            raise HTTPException(status_code=403, detail="ثبت هزینه برای نقش شما مجاز نیست.")
        if payload["payment_method"] == "cash" and payload["amount_toman"] > current_cash_on_hand(command.branch_id, db):
            raise HTTPException(status_code=409, detail="موجودی نقدی صندوق برای پرداخت این هزینه کافی نیست.")
        row = Expense(branch_id=command.branch_id, created_by=user.id,
            amount_toman=payload["amount_toman"], payment_method=payload["payment_method"],
            category=payload["category"], description=payload["description"])
        db.add(row)
        db.flush()
        normalized_category = row.category.replace("ي", "ی").replace("ك", "ک")
        expense_account = "5100" if "تعمیر" in normalized_category else (
            "5000" if any(word in normalized_category for word in ("ملزومات", "کاغذ", "تونر", "جوهر")) else "5200")
        payment_account = "1000" if row.payment_method == "cash" else "1010"
        stamp = row.created_at or datetime.now(timezone.utc)
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=timezone.utc)
        post_source_journal(db, branch_id=row.branch_id,
            entry_date=stamp.astimezone(ZoneInfo("Asia/Tehran")).date(),
            description=f"هزینه ثبت‌شده با دستیار #{row.id}", created_by=user.id,
            source_key=f"expense:{row.id}", lines=[
                (expense_account, row.category, row.amount_toman, 0),
                (payment_account, "پرداخت هزینه", 0, row.amount_toman)])
        result_type = "expense"
    else:
        raise HTTPException(status_code=409, detail="نوع فرمان پشتیبانی نمی‌شود.")
    command.status = "executed"
    command.result_ref = row.id
    command.confirmed_at = datetime.now(timezone.utc)
    db.add(AuditEvent(actor_user_id=user.id, action=f"assistant_{result_type}_confirmed"))
    db.commit()
    return {"id": command.id, "status": command.status,
        "operation": result_type, "result_id": row.id,
        "amount_toman": row.amount_toman}


@router.post("/assistant/commands/{command_id}/cancel")
def cancel_assistant_command(command_id: int, user: User = Depends(current_user),
                             db: Session = Depends(get_db)):
    command = db.get(AssistantCommand, command_id)
    if command is None:
        raise HTTPException(status_code=404, detail="فرمان پیدا نشد.")
    require_branch(user, command.branch_id, db)
    if command.user_id != user.id and user.role != "owner":
        raise HTTPException(status_code=403, detail="لغو این فرمان برای شما مجاز نیست.")
    if command.status != "pending":
        raise HTTPException(status_code=409, detail="فقط فرمان در انتظار تأیید قابل لغو است.")
    command.status = "cancelled"
    db.add(AuditEvent(actor_user_id=user.id, action="assistant_command_cancelled"))
    db.commit()
    return {"id": command.id, "status": command.status}


@router.get("/services")
def list_services(branch_id: int = Query(ge=1, le=9),
                  user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_branch(user, branch_id, db)
    rows = db.scalars(select(ServiceCatalog).where(
        ServiceCatalog.is_active.is_(True),
        (ServiceCatalog.branch_id.is_(None)) | (ServiceCatalog.branch_id == branch_id)
    ).order_by(ServiceCatalog.title)).all()
    return {"services": [{"id": x.id, "branch_id": x.branch_id, "title": x.title,
        "unit": x.unit, "price_toman": x.price_toman} for x in rows]}


@router.post("/services", status_code=201)
def create_service(data: ServiceInput, user: User = Depends(current_user),
                   db: Session = Depends(get_db)):
    if user.role not in {"owner", "branch_manager", "accountant"}:
        raise HTTPException(status_code=403, detail="مدیریت تعرفه خدمات برای نقش شما مجاز نیست.")
    if data.branch_id is not None:
        require_branch(user, data.branch_id, db)
    elif user.role != "owner":
        raise HTTPException(status_code=403, detail="تعرفه سراسری فقط توسط مدیر کل قابل ثبت است.")
    row = ServiceCatalog(branch_id=data.branch_id, title=data.title.strip(),
        unit=data.unit.strip(), price_toman=data.price_toman, created_by=user.id)
    db.add(row)
    db.add(AuditEvent(actor_user_id=user.id, action="service_catalog_created"))
    db.commit()
    db.refresh(row)
    return {"id": row.id, "branch_id": row.branch_id, "title": row.title,
        "unit": row.unit, "price_toman": row.price_toman}


@router.put("/services/{service_id}")
def update_service(service_id: int, data: ServiceUpdateInput,
                   user: User = Depends(current_user), db: Session = Depends(get_db)):
    service = db.get(ServiceCatalog, service_id)
    if service is None:
        raise HTTPException(status_code=404, detail="تعرفه خدمت پیدا نشد.")
    if user.role not in {"owner", "branch_manager", "accountant"}:
        raise HTTPException(status_code=403, detail="ویرایش تعرفه برای نقش شما مجاز نیست.")
    if service.branch_id is None:
        if user.role != "owner":
            raise HTTPException(status_code=403, detail="تعرفه سراسری فقط توسط مدیر کل قابل ویرایش است.")
    else:
        require_branch(user, service.branch_id, db)
    service.title = data.title.strip()
    service.unit = data.unit.strip()
    service.price_toman = data.price_toman
    service.is_active = data.is_active
    db.add(AuditEvent(actor_user_id=user.id, action="service_catalog_updated"))
    db.commit()
    db.refresh(service)
    return {"id": service.id, "branch_id": service.branch_id, "title": service.title,
        "unit": service.unit, "price_toman": service.price_toman,
        "is_active": service.is_active}


@router.post("/orders", status_code=201)
def create_sale_order(data: SaleOrderInput, user: User = Depends(current_user),
                      db: Session = Depends(get_db)):
    require_branch(user, data.branch_id, db)
    if user.role not in {"owner", "branch_manager", "staff"}:
        raise HTTPException(status_code=403, detail="ثبت سفارش برای نقش شما مجاز نیست.")
    order = SaleOrder(branch_id=data.branch_id, created_by=user.id,
        description=data.description.strip(), status="draft")
    db.add(order)
    db.flush()
    total = 0
    for line in data.lines:
        title = (line.title or "").strip()
        unit_price = line.unit_price_toman
        service_id = line.service_id
        if user.role == "staff" and (service_id is None or unit_price is not None):
            raise HTTPException(status_code=403,
                detail="کارمند فقط می‌تواند از تعرفه مصوب شعبه سفارش ثبت کند؛ قیمت دستی مجاز نیست.")
        if service_id is not None:
            service = db.get(ServiceCatalog, service_id)
            if service is None or not service.is_active or (
                service.branch_id is not None and service.branch_id != data.branch_id
            ):
                raise HTTPException(status_code=404, detail="تعرفه خدمت پیدا نشد یا برای این شعبه فعال نیست.")
            if title and title != service.title:
                raise HTTPException(status_code=422, detail="عنوان خدمت با تعرفه انتخاب‌شده مطابقت ندارد.")
            title = service.title
            if unit_price is None:
                unit_price = service.price_toman
        if not title or unit_price is None:
            raise HTTPException(status_code=422, detail="برای هر ردیف، عنوان خدمت و قیمت واحد لازم است.")
        line_total = line.quantity * unit_price
        if line_total > 1_000_000_000_000:
            raise HTTPException(status_code=422, detail="مبلغ ردیف از سقف مجاز بیشتر است.")
        total += line_total
        if total > 1_000_000_000_000:
            raise HTTPException(status_code=422, detail="مبلغ سفارش از سقف مجاز بیشتر است.")
        db.add(SaleOrderLine(order_id=order.id, service_id=service_id, title=title,
            quantity=line.quantity, unit_price_toman=unit_price, line_total_toman=line_total))
    order.total_toman = total
    db.add(AuditEvent(actor_user_id=user.id, action="sale_order_created"))
    db.commit()
    return {"id": order.id, "branch_id": order.branch_id, "status": order.status,
        "total_toman": order.total_toman, "created_at": order.created_at.isoformat()}


def _order_payload(order: SaleOrder, db: Session):
    lines = db.scalars(select(SaleOrderLine).where(
        SaleOrderLine.order_id == order.id).order_by(SaleOrderLine.id)).all()
    return {"id": order.id, "branch_id": order.branch_id, "created_by": order.created_by,
        "status": order.status, "total_toman": order.total_toman,
        "payment_method": order.payment_method, "description": order.description,
        "sale_id": order.sale_id, "created_at": order.created_at.isoformat(),
        "lines": [{"id": x.id, "service_id": x.service_id, "title": x.title,
            "quantity": x.quantity, "unit_price_toman": x.unit_price_toman,
            "line_total_toman": x.line_total_toman} for x in lines]}


@router.get("/orders")
def list_sale_orders(branch_id: int = Query(ge=1, le=9),
                     status: Literal["draft", "confirmed", "completed", "cancelled"] | None = None,
                     limit: int = Query(default=50, ge=1, le=200),
                     user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_branch(user, branch_id, db)
    query = select(SaleOrder).where(SaleOrder.branch_id == branch_id)
    if user.role not in {"owner", "branch_manager", "accountant"}:
        query = query.where(SaleOrder.created_by == user.id)
    if status:
        query = query.where(SaleOrder.status == status)
    rows = db.scalars(query.order_by(SaleOrder.created_at.desc(), SaleOrder.id.desc()).limit(limit)).all()
    return {"orders": [_order_payload(x, db) for x in rows]}


@router.get("/orders/{order_id}")
def get_sale_order(order_id: int, user: User = Depends(current_user),
                   db: Session = Depends(get_db)):
    order = db.get(SaleOrder, order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="سفارش پیدا نشد.")
    require_branch(user, order.branch_id, db)
    if user.role not in {"owner", "branch_manager", "accountant"} and order.created_by != user.id:
        raise HTTPException(status_code=403, detail="دسترسی به این سفارش مجاز نیست.")
    return _order_payload(order, db)


@router.put("/orders/{order_id}")
def edit_sale_order(order_id: int, data: SaleOrderUpdateInput,
                    user: User = Depends(current_user), db: Session = Depends(get_db)):
    order = db.scalar(select(SaleOrder).where(SaleOrder.id == order_id).with_for_update())
    if order is None:
        raise HTTPException(status_code=404, detail="سفارش پیدا نشد.")
    require_branch(user, order.branch_id, db)
    if order.status != "draft":
        raise HTTPException(status_code=409, detail="فقط سفارش پیش‌نویس قابل ویرایش است.")
    if user.role not in {"owner", "branch_manager", "accountant"} and order.created_by != user.id:
        raise HTTPException(status_code=403, detail="ویرایش این سفارش برای شما مجاز نیست.")
    total = 0
    normalized = []
    for line in data.lines:
        title = (line.title or "").strip()
        unit_price = line.unit_price_toman
        service_id = line.service_id
        if user.role == "staff" and (service_id is None or unit_price is not None):
            raise HTTPException(status_code=403,
                detail="کارمند فقط می‌تواند از تعرفه مصوب شعبه سفارش ثبت کند؛ قیمت دستی مجاز نیست.")
        if service_id is not None:
            service = db.get(ServiceCatalog, service_id)
            if service is None or not service.is_active or (
                service.branch_id is not None and service.branch_id != order.branch_id
            ):
                raise HTTPException(status_code=404, detail="تعرفه خدمت پیدا نشد یا برای این شعبه فعال نیست.")
            if title and title != service.title:
                raise HTTPException(status_code=422, detail="عنوان خدمت با تعرفه انتخاب‌شده مطابقت ندارد.")
            title = service.title
            if unit_price is None:
                unit_price = service.price_toman
        if not title or unit_price is None:
            raise HTTPException(status_code=422, detail="برای هر ردیف، عنوان خدمت و قیمت واحد لازم است.")
        line_total = line.quantity * unit_price
        total += line_total
        if line_total > 1_000_000_000_000 or total > 1_000_000_000_000:
            raise HTTPException(status_code=422, detail="مبلغ سفارش از سقف مجاز بیشتر است.")
        normalized.append((service_id, title, line.quantity, unit_price, line_total))
    old_lines = db.scalars(select(SaleOrderLine).where(SaleOrderLine.order_id == order.id)).all()
    for old_line in old_lines:
        db.delete(old_line)
    for service_id, title, quantity, unit_price, line_total in normalized:
        db.add(SaleOrderLine(order_id=order.id, service_id=service_id, title=title,
            quantity=quantity, unit_price_toman=unit_price, line_total_toman=line_total))
    order.total_toman = total
    order.description = data.description.strip()
    order.updated_at = datetime.now(timezone.utc)
    db.add(AuditEvent(actor_user_id=user.id, action="sale_order_edited"))
    db.commit()
    db.refresh(order)
    return _order_payload(order, db)


@router.get("/orders/{order_id}/receipt")
def sale_order_receipt(order_id: int, user: User = Depends(current_user),
                       db: Session = Depends(get_db)):
    order = db.get(SaleOrder, order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="سفارش پیدا نشد.")
    require_branch(user, order.branch_id, db)
    if user.role not in {"owner", "branch_manager", "accountant"} and order.created_by != user.id:
        raise HTTPException(status_code=403, detail="دسترسی به رسید این سفارش مجاز نیست.")
    branch = db.get(Branch, order.branch_id)
    return {"receipt_number": f"MH-{order.branch_id:02d}-{order.id:08d}",
        "branch_name": branch.name if branch else "",
        "order": _order_payload(order, db),
        "issued_at": datetime.now(timezone.utc).isoformat(),
        "payment_status": "پرداخت‌شده" if order.status == "completed" else "پرداخت‌نشده"}


@router.patch("/orders/{order_id}")
def update_sale_order_status(order_id: int, data: SaleOrderStatusInput,
                             user: User = Depends(current_user), db: Session = Depends(get_db)):
    order = db.scalar(select(SaleOrder).where(SaleOrder.id == order_id).with_for_update())
    if order is None:
        raise HTTPException(status_code=404, detail="سفارش پیدا نشد.")
    require_branch(user, order.branch_id, db)
    managers = {"owner", "branch_manager", "accountant"}
    if data.status == "cancelled":
        if user.role not in managers and order.created_by != user.id:
            raise HTTPException(status_code=403, detail="لغو این سفارش برای شما مجاز نیست.")
    elif data.status == "completed":
        if user.role not in managers and not (user.role == "staff" and order.created_by == user.id):
            raise HTTPException(status_code=403, detail="تکمیل سفارش فقط برای مدیر یا ثبت‌کننده همان سفارش مجاز است.")
    elif user.role not in managers:
        raise HTTPException(status_code=403, detail="تأیید سفارش فقط برای مدیر مجاز است.")
    if order.status in {"completed", "cancelled"}:
        raise HTTPException(status_code=409, detail="سفارش نهایی شده و تغییر وضعیت آن مجاز نیست.")
    if data.status == "completed":
        if data.payment_method == "cash":
            require_open_cash_session(order.branch_id, db)
        if data.payment_method is None:
            raise HTTPException(status_code=422, detail="روش پرداخت هنگام تکمیل سفارش الزامی است.")
        if order.sale_id is not None:
            raise HTTPException(status_code=409, detail="برای این سفارش قبلاً فروش ثبت شده است.")
        sale = Sale(branch_id=order.branch_id, created_by=user.id,
            amount_toman=order.total_toman, payment_method=data.payment_method,
            description=f"سفارش #{order.id} - {order.description}".strip(" -"))
        db.add(sale)
        db.flush()
        payment_account = "1000" if data.payment_method == "cash" else "1010"
        stamp = sale.created_at or datetime.now(timezone.utc)
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=timezone.utc)
        post_source_journal(db, branch_id=sale.branch_id,
            entry_date=stamp.astimezone(ZoneInfo("Asia/Tehran")).date(),
            description=f"فروش سفارش #{order.id}", created_by=user.id,
            source_key=f"sale:{sale.id}", lines=[
                (payment_account, "دریافت وجه فروش", sale.amount_toman, 0),
                ("4000", "درآمد خدمات", 0, sale.amount_toman)])
        order.sale_id = sale.id
        order.payment_method = data.payment_method
    order.status = data.status
    order.updated_at = datetime.now(timezone.utc)
    db.add(AuditEvent(actor_user_id=user.id, action=f"sale_order_{data.status}"))
    db.commit()
    db.refresh(order)
    return _order_payload(order, db)


@router.post("/sales", status_code=201)
def create_sale(data: SaleInput, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_branch(user, data.branch_id, db)
    if user.role not in {"owner", "branch_manager"}:
        raise HTTPException(status_code=403,
            detail="ثبت فروش مستقیم فقط برای مدیر مجاز است؛ کارکنان باید از سفارش با تعرفه مصوب استفاده کنند.")
    if data.payment_method == "cash":
        require_open_cash_session(data.branch_id, db)
    sale = Sale(branch_id=data.branch_id, created_by=user.id, amount_toman=data.amount_toman,
                payment_method=data.payment_method, description=data.description.strip())
    db.add(sale)
    db.flush()
    payment_account = "1000" if data.payment_method == "cash" else "1010"
    stamp = sale.created_at
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    journal_date = stamp.astimezone(ZoneInfo("Asia/Tehran")).date()
    post_source_journal(db, branch_id=sale.branch_id, entry_date=journal_date,
        description=f"ثبت خودکار فروش #{sale.id}", created_by=user.id,
        source_key=f"sale:{sale.id}", lines=[
            (payment_account, "دریافت وجه فروش", sale.amount_toman, 0),
            ("4000", "درآمد خدمات", 0, sale.amount_toman),
        ])
    db.commit()
    db.refresh(sale)
    return {"id": sale.id, "branch_id": sale.branch_id, "amount_toman": sale.amount_toman,
            "payment_method": sale.payment_method, "created_at": sale.created_at.isoformat()}


@router.post("/expenses", status_code=201)
def create_expense(data: ExpenseInput, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_branch(user, data.branch_id, db)
    if user.role not in {"owner", "branch_manager", "accountant"}:
        raise HTTPException(status_code=403, detail="ثبت هزینه برای نقش شما مجاز نیست.")
    if data.payment_method == "cash":
        require_open_cash_session(data.branch_id, db)
    if data.payment_method == "cash" and data.amount_toman > current_cash_on_hand(data.branch_id, db):
        raise HTTPException(status_code=409, detail="موجودی نقدی صندوق برای پرداخت این هزینه کافی نیست.")
    expense = Expense(branch_id=data.branch_id, created_by=user.id, amount_toman=data.amount_toman,
                      payment_method=data.payment_method, category=data.category.strip(),
                      description=data.description.strip())
    db.add(expense)
    db.flush()
    payment_account = "1000" if data.payment_method == "cash" else "1010"
    category = expense.category.strip()
    normalized = category.replace("ي", "ی").replace("ك", "ک")
    expense_account = "5100" if "تعمیر" in normalized else (
        "5000" if any(word in normalized for word in ("ملزومات", "کاغذ", "تونر", "جوهر")) else "5200")
    stamp = expense.created_at
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    journal_date = stamp.astimezone(ZoneInfo("Asia/Tehran")).date()
    post_source_journal(db, branch_id=expense.branch_id, entry_date=journal_date,
        description=f"ثبت خودکار هزینه #{expense.id} - {category}", created_by=user.id,
        source_key=f"expense:{expense.id}", lines=[
            (expense_account, category, expense.amount_toman, 0),
            (payment_account, "پرداخت هزینه", 0, expense.amount_toman),
        ])
    db.commit()
    db.refresh(expense)
    return {"id": expense.id, "branch_id": expense.branch_id, "amount_toman": expense.amount_toman,
            "payment_method": expense.payment_method, "category": expense.category,
            "created_at": expense.created_at.isoformat()}


def require_open_cash_session(branch_id: int, db: Session):
    # Lazy import avoids the business <-> cash_sessions module cycle.
    from cash_sessions import CashSession
    session = db.scalar(select(CashSession).where(
        CashSession.branch_id == branch_id, CashSession.status == "open").with_for_update())
    if session is None:
        raise HTTPException(status_code=409, detail="برای عملیات نقدی ابتدا باید شیفت صندوق شعبه باز شود.")
    return session


def current_cash_on_hand(branch_id: int, db: Session) -> int:
    # Import lazily because cash_sessions depends on this module.
    from cash_sessions import CashSession, session_expected_balance
    active = db.scalar(select(CashSession).where(
        CashSession.branch_id == branch_id, CashSession.status == "open"))
    if active is not None:
        return session_expected_balance(active, db)
    latest = db.scalar(select(CashSession).where(
        CashSession.branch_id == branch_id, CashSession.status == "closed")
        .order_by(CashSession.closed_at.desc()).limit(1))
    start_at = latest.closed_at if latest is not None else None
    if latest is not None:
        base = int(latest.counted_balance_toman or 0)
    else:
        base = 0
    filters = [Sale.branch_id == branch_id, Sale.payment_method == "cash"]
    sale_query = select(func.coalesce(func.sum(Sale.amount_toman), 0)).where(*filters)
    expense_query = select(func.coalesce(func.sum(Expense.amount_toman), 0)).where(
        Expense.branch_id == branch_id, Expense.payment_method == "cash")
    deposit_query = select(func.coalesce(func.sum(CashMovement.amount_toman), 0)).where(
        CashMovement.branch_id == branch_id, CashMovement.movement_type == "deposit")
    withdrawal_query = select(func.coalesce(func.sum(CashMovement.amount_toman), 0)).where(
        CashMovement.branch_id == branch_id, CashMovement.movement_type == "withdrawal")
    if start_at is not None:
        sale_query = sale_query.where(Sale.created_at > start_at)
        expense_query = expense_query.where(Expense.created_at > start_at)
        deposit_query = deposit_query.where(CashMovement.created_at > start_at)
        withdrawal_query = withdrawal_query.where(CashMovement.created_at > start_at)
    return base + int(db.scalar(sale_query) or 0) - int(db.scalar(expense_query) or 0) + int(
        db.scalar(deposit_query) or 0) - int(db.scalar(withdrawal_query) or 0)


@router.post("/cash-movements", status_code=201)
def create_cash_movement(data: CashMovementInput, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_branch(user, data.branch_id, db)
    if user.role not in {"owner", "branch_manager", "accountant"}:
        raise HTTPException(status_code=403, detail="ثبت واریز و برداشت برای نقش شما مجاز نیست.")
    require_open_cash_session(data.branch_id, db)
    if data.movement_type == "withdrawal":
        available = current_cash_on_hand(data.branch_id, db)
        if data.amount_toman > available:
            raise HTTPException(status_code=409, detail="موجودی نقدی صندوق برای این برداشت کافی نیست.")
    movement = CashMovement(branch_id=data.branch_id, created_by=user.id,
                            movement_type=data.movement_type, amount_toman=data.amount_toman,
                            description=data.description.strip())
    db.add(movement)
    db.flush()
    stamp = movement.created_at or datetime.now(timezone.utc)
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    if data.movement_type == "deposit":
        journal_lines = [
            ("1000", "افزایش وجه نقد صندوق", movement.amount_toman, 0),
            ("3000", "تزریق سرمایه به صندوق", 0, movement.amount_toman),
        ]
        memo = "تزریق سرمایه به صندوق"
    else:
        journal_lines = [
            ("3100", "برداشت مالک", movement.amount_toman, 0),
            ("1000", "خروج وجه نقد از صندوق", 0, movement.amount_toman),
        ]
        memo = "برداشت مالک از صندوق"
    post_source_journal(db, branch_id=movement.branch_id,
        entry_date=stamp.astimezone(ZoneInfo("Asia/Tehran")).date(),
        description=f"{memo} #{movement.id}", created_by=user.id,
        source_key=f"cash-movement:{movement.id}", lines=journal_lines)
    db.commit()
    db.refresh(movement)
    return {"id": movement.id, "branch_id": movement.branch_id,
            "movement_type": movement.movement_type, "amount_toman": movement.amount_toman,
            "created_at": movement.created_at.isoformat()}


@router.get("/dashboard")
def dashboard(branch_id: int | None = Query(default=None, ge=1, le=9),
              user: User = Depends(current_user), db: Session = Depends(get_db)):
    if user.role not in {"owner", "branch_manager", "accountant"}:
        raise HTTPException(status_code=403, detail="گزارش مالی داشبورد برای نقش شما مجاز نیست.")
    allowed = permitted_branch_ids(user)
    if branch_id is not None:
        require_branch(user, branch_id, db)
        branch_ids = [branch_id]
    elif allowed is None:
        branch_ids = [b.id for b in db.scalars(select(Branch)).all()]
    else:
        branch_ids = allowed
    if not branch_ids:
        return {"branch_count": 0, "sales_today_toman": 0, "cash_sales_today_toman": 0,
                "card_sales_today_toman": 0, "expenses_today_toman": 0,
                "cash_expenses_today_toman": 0, "cash_balance_toman": 0, "branches": []}

    start = _today_start()
    def total(model, *filters):
        value = db.scalar(select(func.coalesce(func.sum(model.amount_toman), 0)).where(
            model.branch_id.in_(branch_ids), *filters))
        return int(value or 0)

    sales_today = total(Sale, Sale.created_at >= start)
    cash_sales = total(Sale, Sale.created_at >= start, Sale.payment_method == "cash")
    card_sales = total(Sale, Sale.created_at >= start, Sale.payment_method == "card")
    expenses_today = total(Expense, Expense.created_at >= start)
    cash_expenses = total(Expense, Expense.created_at >= start, Expense.payment_method == "cash")
    deposits = total(CashMovement, CashMovement.movement_type == "deposit")
    withdrawals = total(CashMovement, CashMovement.movement_type == "withdrawal")
    cash_sales_all = total(Sale, Sale.payment_method == "cash")
    cash_expenses_all = total(Expense, Expense.payment_method == "cash")
    # Respect the current cash session opening/counting baseline where one exists.
    cash_balance = sum(current_cash_on_hand(branch_id, db) for branch_id in branch_ids)

    rows = []
    for branch in db.scalars(select(Branch).where(Branch.id.in_(branch_ids)).order_by(Branch.id)).all():
        branch_sales = int(db.scalar(select(func.coalesce(func.sum(Sale.amount_toman), 0)).where(
            Sale.branch_id == branch.id, Sale.created_at >= start)) or 0)
        rows.append({"id": branch.id, "name": branch.name, "sales_today_toman": branch_sales})
    return {"branch_count": len(branch_ids), "sales_today_toman": sales_today,
            "cash_sales_today_toman": cash_sales, "card_sales_today_toman": card_sales,
            "expenses_today_toman": expenses_today, "cash_expenses_today_toman": cash_expenses,
            "cash_balance_toman": cash_balance, "branches": rows}



@router.get("/reports/profit-loss")
def profit_loss_report(
    start_date: date = Query(),
    end_date: date = Query(),
    branch_id: int | None = Query(default=None, ge=1, le=9),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """Operational P&L plus payment-channel and cash-movement reconciliation."""
    if user.role not in {"owner", "branch_manager", "accountant"}:
        raise HTTPException(status_code=403, detail="مشاهده گزارش مالی برای نقش شما مجاز نیست.")
    if end_date < start_date:
        raise HTTPException(status_code=400, detail="تاریخ پایان نباید قبل از تاریخ شروع باشد.")
    if (end_date - start_date).days > 366:
        raise HTTPException(status_code=400, detail="بازه گزارش حداکثر ۳۶۶ روز است.")

    allowed = permitted_branch_ids(user)
    if branch_id is not None:
        require_branch(user, branch_id, db)
        branch_ids = [branch_id]
    elif allowed is None:
        branch_ids = [b.id for b in db.scalars(select(Branch)).all()]
    else:
        branch_ids = allowed
    if not branch_ids:
        return {"start_date": start_date.isoformat(), "end_date": end_date.isoformat(),
                "branch_count": 0, "sales_toman": 0, "cash_sales_toman": 0,
                "card_sales_toman": 0, "expenses_toman": 0, "cash_expenses_toman": 0,
                "card_expenses_toman": 0, "deposits_toman": 0, "withdrawals_toman": 0,
                "cash_net_movement_toman": 0, "net_result_toman": 0, "branches": []}

    start_local = datetime.combine(start_date, time.min, tzinfo=ZoneInfo("Asia/Tehran"))
    end_exclusive_local = datetime.combine(end_date + timedelta(days=1), time.min,
                                           tzinfo=ZoneInfo("Asia/Tehran"))
    start_utc = start_local.astimezone(timezone.utc)
    end_utc = end_exclusive_local.astimezone(timezone.utc)

    def total(model, *filters):
        value = db.scalar(select(func.coalesce(func.sum(model.amount_toman), 0)).where(
            model.branch_id.in_(branch_ids), model.created_at >= start_utc,
            model.created_at < end_utc, *filters))
        return int(value or 0)

    totals = {
        "cash_sales_toman": total(Sale, Sale.payment_method == "cash"),
        "card_sales_toman": total(Sale, Sale.payment_method == "card"),
        "cash_expenses_toman": total(Expense, Expense.payment_method == "cash"),
        "card_expenses_toman": total(Expense, Expense.payment_method == "card"),
        "deposits_toman": total(CashMovement, CashMovement.movement_type == "deposit"),
        "withdrawals_toman": total(CashMovement, CashMovement.movement_type == "withdrawal"),
    }
    totals["sales_toman"] = totals["cash_sales_toman"] + totals["card_sales_toman"]
    totals["expenses_toman"] = totals["cash_expenses_toman"] + totals["card_expenses_toman"]
    totals["net_result_toman"] = totals["sales_toman"] - totals["expenses_toman"]
    totals["cash_net_movement_toman"] = (
        totals["cash_sales_toman"] - totals["cash_expenses_toman"]
        + totals["deposits_toman"] - totals["withdrawals_toman"]
    )

    rows = []
    branches = db.scalars(select(Branch).where(Branch.id.in_(branch_ids)).order_by(Branch.id)).all()
    for branch in branches:
        def branch_total(model, *filters):
            value = db.scalar(select(func.coalesce(func.sum(model.amount_toman), 0)).where(
                model.branch_id == branch.id, model.created_at >= start_utc,
                model.created_at < end_utc, *filters))
            return int(value or 0)
        cash_sales = branch_total(Sale, Sale.payment_method == "cash")
        card_sales = branch_total(Sale, Sale.payment_method == "card")
        cash_expenses = branch_total(Expense, Expense.payment_method == "cash")
        card_expenses = branch_total(Expense, Expense.payment_method == "card")
        deposits = branch_total(CashMovement, CashMovement.movement_type == "deposit")
        withdrawals = branch_total(CashMovement, CashMovement.movement_type == "withdrawal")
        sales = cash_sales + card_sales
        expenses = cash_expenses + card_expenses
        rows.append({
            "branch_id": branch.id, "branch_name": branch.name,
            "cash_sales_toman": cash_sales, "card_sales_toman": card_sales,
            "sales_toman": sales, "cash_expenses_toman": cash_expenses,
            "card_expenses_toman": card_expenses, "expenses_toman": expenses,
            "deposits_toman": deposits, "withdrawals_toman": withdrawals,
            "cash_net_movement_toman": cash_sales - cash_expenses + deposits - withdrawals,
            "net_result_toman": sales - expenses,
        })
    return {"start_date": start_date.isoformat(), "end_date": end_date.isoformat(),
            "branch_count": len(branch_ids), **totals, "branches": rows}


@router.get("/inventory")
def list_inventory(branch_id: int = Query(ge=1, le=9),
                   user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_branch(user, branch_id, db)
    if user.role not in {"owner", "branch_manager", "accountant", "warehouse"}:
        raise HTTPException(status_code=403, detail="مشاهده موجودی انبار برای نقش شما مجاز نیست.")
    items = db.scalars(select(InventoryItem).where(
        InventoryItem.branch_id == branch_id).order_by(InventoryItem.name)).all()
    minimums = {row.item_id: row.minimum_quantity for row in db.scalars(
        select(InventoryMinimumStock).where(InventoryMinimumStock.branch_id == branch_id)).all()}
    return {"branch_id": branch_id, "items": [
        {"id": item.id, "name": item.name, "unit": item.unit,
         "quantity": item.quantity, "average_unit_cost_toman": item.average_unit_cost_toman,
         "stock_value_toman": item.quantity * item.average_unit_cost_toman,
         "minimum_quantity": minimums.get(item.id, 0),
         "updated_at": item.updated_at.isoformat()}
        for item in items
    ]}


@router.get("/inventory/valuation")
def inventory_valuation(branch_id: int = Query(ge=1, le=9),
                         user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_branch(user, branch_id, db)
    if user.role not in {"owner", "branch_manager", "accountant", "warehouse"}:
        raise HTTPException(status_code=403, detail="گزارش ارزش موجودی برای نقش شما مجاز نیست.")
    items = db.scalars(select(InventoryItem).where(
        InventoryItem.branch_id == branch_id).order_by(InventoryItem.name)).all()
    rows = [{"item_id": item.id, "name": item.name, "unit": item.unit,
        "quantity": item.quantity, "average_unit_cost_toman": item.average_unit_cost_toman,
        "stock_value_toman": item.quantity * item.average_unit_cost_toman}
        for item in items]
    return {"branch_id": branch_id, "items": rows,
        "total_stock_value_toman": sum(row["stock_value_toman"] for row in rows),
        "unvalued_items": sum(1 for row in rows if row["quantity"] > 0 and row["average_unit_cost_toman"] == 0)}


@router.get("/inventory/alerts")
def inventory_low_stock(branch_id: int = Query(ge=1, le=9),
                        user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_branch(user, branch_id, db)
    if user.role not in {"owner", "branch_manager", "accountant", "warehouse"}:
        raise HTTPException(status_code=403, detail="مشاهده هشدارهای انبار برای نقش شما مجاز نیست.")
    rows = db.execute(select(InventoryItem, InventoryMinimumStock.minimum_quantity)
        .outerjoin(InventoryMinimumStock, (InventoryMinimumStock.item_id == InventoryItem.id) &
                   (InventoryMinimumStock.branch_id == InventoryItem.branch_id))
        .where(InventoryItem.branch_id == branch_id,
               InventoryMinimumStock.minimum_quantity.is_not(None),
               InventoryItem.quantity <= InventoryMinimumStock.minimum_quantity)
        .order_by(InventoryItem.quantity, InventoryItem.name)).all()
    return {"branch_id": branch_id, "alerts": [
        {"item_id": item.id, "name": item.name, "unit": item.unit,
         "quantity": item.quantity, "minimum_quantity": int(minimum)}
        for item, minimum in rows]}


@router.put("/inventory/items/{item_id}/minimum-stock")
def set_inventory_minimum(item_id: int, data: InventoryMinimumStockInput,
                           user: User = Depends(current_user), db: Session = Depends(get_db)):
    item = db.get(InventoryItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="کالا پیدا نشد.")
    require_branch(user, item.branch_id, db)
    if user.role not in {"owner", "branch_manager", "warehouse"}:
        raise HTTPException(status_code=403, detail="تنظیم حداقل موجودی برای نقش شما مجاز نیست.")
    row = db.scalar(select(InventoryMinimumStock).where(
        InventoryMinimumStock.item_id == item_id,
        InventoryMinimumStock.branch_id == item.branch_id).with_for_update())
    if row is None:
        row = InventoryMinimumStock(branch_id=item.branch_id, item_id=item_id,
            minimum_quantity=data.minimum_quantity, updated_by=user.id)
        db.add(row)
    else:
        row.minimum_quantity = data.minimum_quantity
        row.updated_by = user.id
        row.updated_at = datetime.now(timezone.utc)
    db.add(AuditEvent(actor_user_id=user.id, action="inventory_minimum_stock_updated"))
    db.commit()
    return {"item_id": item_id, "branch_id": item.branch_id,
        "minimum_quantity": row.minimum_quantity}


@router.post("/inventory/stocktakes", status_code=201)
def create_inventory_stocktake(data: InventoryStocktakeInput,
                               user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_branch(user, data.branch_id, db)
    if user.role not in {"owner", "branch_manager", "warehouse"}:
        raise HTTPException(status_code=403, detail="انبارگردانی برای نقش شما مجاز نیست.")
    item_ids = [line.item_id for line in data.items]
    if len(item_ids) != len(set(item_ids)):
        raise HTTPException(status_code=422, detail="هر کالا باید فقط یک‌بار در برگه انبارگردانی بیاید.")
    stocktake = InventoryStocktake(branch_id=data.branch_id, created_by=user.id,
        note=data.note.strip())
    db.add(stocktake)
    db.flush()
    results = []
    now = datetime.now(timezone.utc)
    for count in data.items:
        item = db.scalar(select(InventoryItem).where(
            InventoryItem.id == count.item_id,
            InventoryItem.branch_id == data.branch_id).with_for_update())
        if item is None:
            raise HTTPException(status_code=404, detail="یکی از کالاها در این شعبه پیدا نشد.")
        before = item.quantity
        difference = count.counted_quantity - before
        db.add(InventoryStocktakeLine(stocktake_id=stocktake.id, item_id=item.id,
            item_name=item.name, system_quantity=before,
            counted_quantity=count.counted_quantity, difference=difference))
        if difference:
            movement_type = "in" if difference > 0 else "out"
            unit_cost = item.average_unit_cost_toman
            movement = InventoryMovement(item_id=item.id, branch_id=data.branch_id,
                created_by=user.id, movement_type=movement_type, quantity=abs(difference),
                description=f"اصلاح انبارگردانی #{stocktake.id}")
            db.add(movement)
            item.quantity = count.counted_quantity
            if unit_cost > 0:
                db.flush()
                adjustment_value = abs(difference) * unit_cost
                if difference < 0:
                    lines = [("5200", "هزینه کسری/ضایعات انبار", adjustment_value, 0),
                             ("1100", "کاهش موجودی کالا", 0, adjustment_value)]
                else:
                    lines = [("1100", "افزایش موجودی کالا", adjustment_value, 0),
                             ("5200", "اصلاح مثبت موجودی", 0, adjustment_value)]
                post_source_journal(db, branch_id=data.branch_id,
                    entry_date=now.astimezone(ZoneInfo("Asia/Tehran")).date(),
                    description=f"اثر مالی انبارگردانی #{stocktake.id}",
                    created_by=user.id, source_key=f"stocktake:{stocktake.id}:item:{item.id}",
                    lines=lines)
            if item.quantity == 0:
                item.average_unit_cost_toman = 0
            item.updated_at = now
        results.append({"item_id": item.id, "name": item.name,
            "system_quantity": before, "counted_quantity": count.counted_quantity,
            "difference": difference})
    db.add(AuditEvent(actor_user_id=user.id, action="inventory_stocktake_created"))
    db.commit()
    return {"id": stocktake.id, "branch_id": data.branch_id,
        "note": stocktake.note, "created_at": stocktake.created_at.isoformat(),
        "items": results}


@router.get("/inventory/stocktakes")
def list_inventory_stocktakes(branch_id: int = Query(ge=1, le=9),
                              limit: int = Query(default=30, ge=1, le=100),
                              user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_branch(user, branch_id, db)
    if user.role not in {"owner", "branch_manager", "warehouse"}:
        raise HTTPException(status_code=403, detail="سوابق انبارگردانی برای نقش شما مجاز نیست.")
    rows = db.scalars(select(InventoryStocktake).where(
        InventoryStocktake.branch_id == branch_id)
        .order_by(InventoryStocktake.created_at.desc()).limit(limit)).all()
    return {"stocktakes": [{"id": x.id, "note": x.note,
        "created_at": x.created_at.isoformat(),
        "items": [{"item_id": line.item_id, "item_name": line.item_name,
            "system_quantity": line.system_quantity, "counted_quantity": line.counted_quantity,
            "difference": line.difference} for line in db.scalars(select(InventoryStocktakeLine)
                .where(InventoryStocktakeLine.stocktake_id == x.id)).all()]}
        for x in rows]}


@router.get("/inventory/movements")
def inventory_movements(branch_id: int = Query(ge=1, le=9),
                        limit: int = Query(default=50, ge=1, le=200),
                        user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_branch(user, branch_id, db)
    if user.role not in {"owner", "branch_manager", "warehouse"}:
        raise HTTPException(status_code=403, detail="مشاهده تاریخچه انبار برای نقش شما مجاز نیست.")
    rows = db.execute(
        select(InventoryMovement, InventoryItem.name)
        .join(InventoryItem, InventoryItem.id == InventoryMovement.item_id)
        .where(InventoryMovement.branch_id == branch_id)
        .order_by(InventoryMovement.created_at.desc(), InventoryMovement.id.desc())
        .limit(limit)
    ).all()
    return {"branch_id": branch_id, "movements": [
        {"id": movement.id, "item_id": movement.item_id, "item_name": item_name,
         "movement_type": movement.movement_type, "quantity": movement.quantity,
         "description": movement.description, "created_by": movement.created_by,
         "created_at": movement.created_at.isoformat()}
        for movement, item_name in rows
    ]}


@router.post("/inventory/adjustments", status_code=201)
def adjust_inventory(data: InventoryAdjustmentInput,
                     user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_branch(user, data.branch_id, db)
    if user.role not in {"owner", "branch_manager", "warehouse"}:
        raise HTTPException(status_code=403, detail="مدیریت موجودی برای نقش شما مجاز نیست.")
    name = data.item_name.strip()
    item = db.scalar(select(InventoryItem).where(
        InventoryItem.branch_id == data.branch_id, InventoryItem.name == name).with_for_update())
    if item is None:
        if data.movement_type in {"out", "waste"}:
            raise HTTPException(status_code=409, detail="کالای موردنظر در انبار این شعبه موجود نیست.")
        item = InventoryItem(branch_id=data.branch_id, name=name, unit=data.unit.strip(), quantity=0)
        db.add(item)
        db.flush()
    if item.unit != data.unit.strip():
        raise HTTPException(status_code=409, detail="واحد کالای موجود با واحد درخواستی متفاوت است.")
    if data.movement_type == "waste" and item.average_unit_cost_toman <= 0:
        raise HTTPException(status_code=409, detail="برای ثبت ضایعات، بهای میانگین کالا باید مشخص باشد.")
    unit_cost_before = item.average_unit_cost_toman
    new_quantity = item.quantity + data.quantity if data.movement_type == "in" else item.quantity - data.quantity
    if new_quantity < 0:
        raise HTTPException(status_code=409, detail="موجودی کافی نیست؛ خروجی بیشتر از موجودی مجاز نیست.")
    previous_value = item.quantity * item.average_unit_cost_toman
    if data.movement_type == "in" and data.unit_cost_toman is not None:
        incoming_value = data.quantity * data.unit_cost_toman
        item.average_unit_cost_toman = (previous_value + incoming_value) // new_quantity
    item.quantity = new_quantity
    if item.quantity == 0:
        item.average_unit_cost_toman = 0
    item.updated_at = datetime.now(timezone.utc)
    movement = InventoryMovement(item_id=item.id, branch_id=data.branch_id, created_by=user.id,
                                 movement_type=data.movement_type, quantity=data.quantity,
                                 description=data.description.strip())
    db.add(movement)
    if data.movement_type == "waste":
        db.flush()
        waste_value = data.quantity * unit_cost_before
        post_source_journal(db, branch_id=data.branch_id,
            entry_date=datetime.now(timezone.utc).astimezone(ZoneInfo("Asia/Tehran")).date(),
            description="ثبت مالی ضایعات انبار",
            created_by=user.id, source_key=f"inventory-waste:{movement.id}",
            lines=[("5200", "هزینه ضایعات انبار", waste_value, 0),
                   ("1100", "کاهش موجودی کالا", 0, waste_value)])
    db.commit()
    db.refresh(item)
    return {"item_id": item.id, "branch_id": item.branch_id, "name": item.name,
            "unit": item.unit, "quantity": item.quantity, "movement_type": data.movement_type}


@router.post("/inventory/transfers", status_code=201)
def transfer_inventory(data: InventoryTransferInput,
                       user: User = Depends(current_user), db: Session = Depends(get_db)):
    if data.source_branch_id == data.target_branch_id:
        raise HTTPException(status_code=422, detail="شعبه مبدأ و مقصد باید متفاوت باشند.")
    require_branch(user, data.source_branch_id, db)
    require_branch(user, data.target_branch_id, db)
    if user.role not in {"owner", "branch_manager", "warehouse"}:
        raise HTTPException(status_code=403, detail="انتقال کالا برای نقش شما مجاز نیست.")
    name, unit = data.item_name.strip(), data.unit.strip()
    source = db.scalar(select(InventoryItem).where(
        InventoryItem.branch_id == data.source_branch_id,
        InventoryItem.name == name).with_for_update())
    if source is None or source.unit != unit:
        raise HTTPException(status_code=404, detail="کالای موردنظر با همین واحد در انبار مبدأ پیدا نشد.")
    if source.quantity < data.quantity:
        raise HTTPException(status_code=409, detail="موجودی شعبه مبدأ برای این انتقال کافی نیست.")
    target = db.scalar(select(InventoryItem).where(
        InventoryItem.branch_id == data.target_branch_id,
        InventoryItem.name == name).with_for_update())
    if target is not None and target.unit != unit:
        raise HTTPException(status_code=409, detail="واحد کالای موجود در شعبه مقصد متفاوت است.")
    if target is None:
        target = InventoryItem(branch_id=data.target_branch_id, name=name, unit=unit, quantity=0)
        db.add(target)
        db.flush()
    moved_value = data.quantity * source.average_unit_cost_toman
    target_value = target.quantity * target.average_unit_cost_toman
    source.quantity -= data.quantity
    target.quantity += data.quantity
    target.average_unit_cost_toman = (target_value + moved_value) // target.quantity if target.quantity else 0
    if source.quantity == 0:
        source.average_unit_cost_toman = 0
    now = datetime.now(timezone.utc)
    source.updated_at = now
    target.updated_at = now
    transfer = InventoryTransfer(source_branch_id=data.source_branch_id,
        target_branch_id=data.target_branch_id, item_name=name, unit=unit,
        quantity=data.quantity, created_by=user.id, description=data.description.strip())
    db.add(transfer)
    db.flush()
    db.add_all([
        InventoryMovement(item_id=source.id, branch_id=data.source_branch_id,
            created_by=user.id, movement_type="out", quantity=data.quantity,
            description=f"انتقال شماره {transfer.id} به شعبه {data.target_branch_id}"),
        InventoryMovement(item_id=target.id, branch_id=data.target_branch_id,
            created_by=user.id, movement_type="in", quantity=data.quantity,
            description=f"انتقال شماره {transfer.id} از شعبه {data.source_branch_id}"),
    ])
    db.commit()
    return {"id": transfer.id, "source_branch_id": transfer.source_branch_id,
        "target_branch_id": transfer.target_branch_id, "item_name": transfer.item_name,
        "unit": transfer.unit, "quantity": transfer.quantity,
        "source_remaining_quantity": source.quantity, "target_quantity": target.quantity,
        "created_at": transfer.created_at.isoformat()}


@router.get("/inventory/transfers")
def list_inventory_transfers(branch_id: int = Query(ge=1, le=9),
        limit: int = Query(default=50, ge=1, le=200),
        user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_branch(user, branch_id, db)
    if user.role not in {"owner", "branch_manager", "warehouse"}:
        raise HTTPException(status_code=403, detail="مشاهده انتقال‌های انبار برای نقش شما مجاز نیست.")
    rows = db.scalars(select(InventoryTransfer).where(
        (InventoryTransfer.source_branch_id == branch_id) |
        (InventoryTransfer.target_branch_id == branch_id)
    ).order_by(InventoryTransfer.created_at.desc(), InventoryTransfer.id.desc()).limit(limit)).all()
    return {"transfers": [{"id": x.id, "source_branch_id": x.source_branch_id,
        "target_branch_id": x.target_branch_id, "item_name": x.item_name,
        "unit": x.unit, "quantity": x.quantity, "description": x.description,
        "created_at": x.created_at.isoformat()} for x in rows]}



@router.get("/transactions")
def list_transactions(branch_id: int = Query(ge=1, le=9), limit: int = Query(default=30, ge=1, le=100),
                      user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_branch(user, branch_id, db)
    if user.role not in {"owner", "branch_manager", "accountant"}:
        raise HTTPException(status_code=403, detail="مشاهده تراکنش‌های شعبه برای نقش شما مجاز نیست.")
    sales = db.scalars(select(Sale).where(Sale.branch_id == branch_id).order_by(Sale.created_at.desc()).limit(limit)).all()
    expenses = db.scalars(select(Expense).where(Expense.branch_id == branch_id).order_by(Expense.created_at.desc()).limit(limit)).all()
    movements = db.scalars(select(CashMovement).where(CashMovement.branch_id == branch_id).order_by(CashMovement.created_at.desc()).limit(limit)).all()
    items = ([{"type": "sale", "id": x.id, "amount_toman": x.amount_toman, "payment_method": x.payment_method,
               "description": x.description, "created_at": x.created_at.isoformat()} for x in sales]
             + [{"type": "expense", "id": x.id, "amount_toman": x.amount_toman, "payment_method": x.payment_method,
                 "description": x.description, "created_at": x.created_at.isoformat()} for x in expenses]
             + [{"type": x.movement_type, "id": x.id, "amount_toman": x.amount_toman,
                 "description": x.description, "created_at": x.created_at.isoformat()} for x in movements])
    items.sort(key=lambda x: x["created_at"], reverse=True)
    return {"transactions": items[:limit]}


@router.get("/reports/profit-loss.xlsx")
def export_profit_loss_excel(
    start_date: date = Query(),
    end_date: date = Query(),
    branch_id: int | None = Query(default=None, ge=1, le=9),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    report = profit_loss_report(start_date, end_date, branch_id, user, db)
    start_local = datetime.combine(start_date, time.min, tzinfo=ZoneInfo("Asia/Tehran"))
    end_exclusive_local = datetime.combine(end_date + timedelta(days=1), time.min,
                                           tzinfo=ZoneInfo("Asia/Tehran"))
    start_utc = start_local.astimezone(timezone.utc)
    end_utc = end_exclusive_local.astimezone(timezone.utc)
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "گزارش مالی"
    sheet.sheet_view.rightToLeft = True
    sheet.merge_cells("A1:K1")
    sheet["A1"] = "گزارش جامع مالی مهدیار"
    sheet["A1"].font = Font(name="Arial", size=16, bold=True, color="FFFFFF")
    sheet["A1"].fill = PatternFill("solid", fgColor="17283F")
    sheet["A1"].alignment = Alignment(horizontal="center", vertical="center")
    sheet.row_dimensions[1].height = 30
    sheet.merge_cells("A2:K2")
    sheet["A2"] = f"بازه گزارش: {start_date.isoformat()} تا {end_date.isoformat()} | مبالغ به تومان"
    sheet["A2"].alignment = Alignment(horizontal="right")
    headers = ["شعبه", "فروش نقدی", "فروش کارت‌خوان", "جمع فروش",
               "هزینه نقدی", "هزینه کارت", "جمع هزینه", "واریز صندوق",
               "برداشت صندوق", "گردش خالص نقدی", "سود/زیان عملیاتی"]
    sheet.append(headers)
    for cell in sheet[3]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="31516F")
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    for row in report["branches"]:
        sheet.append([
            row["branch_name"], row["cash_sales_toman"], row["card_sales_toman"],
            row["sales_toman"], row["cash_expenses_toman"], row["card_expenses_toman"],
            row["expenses_toman"], row["deposits_toman"], row["withdrawals_toman"],
            row["cash_net_movement_toman"], row["net_result_toman"],
        ])
    total_row = sheet.max_row + 1
    sheet.append([
        "جمع کل", report["cash_sales_toman"], report["card_sales_toman"],
        report["sales_toman"], report["cash_expenses_toman"], report["card_expenses_toman"],
        report["expenses_toman"], report["deposits_toman"], report["withdrawals_toman"],
        report["cash_net_movement_toman"], report["net_result_toman"],
    ])
    for cell in sheet[total_row]:
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="E8EEF4")
    for row in sheet.iter_rows(min_row=4, min_col=2, max_col=11):
        for cell in row:
            cell.number_format = '#,##0;[Red](#,##0)'
            cell.alignment = Alignment(horizontal="center")
    widths = [24, 18, 20, 18, 18, 18, 18, 18, 18, 20, 22]
    for index, width in enumerate(widths, start=1):
        sheet.column_dimensions[chr(64 + index)].width = width
    sheet.freeze_panes = "A4"
    sheet.auto_filter.ref = f"A3:K{max(3, total_row - 1)}"
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    sheet.page_setup.orientation = "landscape"
    sheet.page_setup.paperSize = sheet.PAPERSIZE_A4
    sheet.page_setup.fitToWidth = 1
    sheet.page_setup.fitToHeight = 0
    sheet.print_title_rows = "1:3"
    sheet.sheet_properties.pageSetUpPr.autoPageBreaks = False
    sheet.sheet_properties.pageSetUpPr.fitToPage = True

    # A second, auditable ledger sheet keeps every source transaction visible
    # instead of making the manager rely only on branch-level aggregates.
    detail = workbook.create_sheet("ریز تراکنش‌ها")
    detail.sheet_view.rightToLeft = True
    detail.merge_cells("A1:H1")
    detail["A1"] = "ریز گردش‌های مالی ثبت‌شده"
    detail["A1"].font = Font(name="Arial", size=14, bold=True, color="FFFFFF")
    detail["A1"].fill = PatternFill("solid", fgColor="17283F")
    detail["A1"].alignment = Alignment(horizontal="center")
    detail.append(["تاریخ و ساعت تهران", "شعبه", "نوع تراکنش", "روش پرداخت",
                   "مبلغ (تومان)", "شرح", "ثبت‌کننده", "شناسه"])
    for cell in detail[2]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="31516F")
        cell.alignment = Alignment(horizontal="center", wrap_text=True)

    report_branch_ids = [row["branch_id"] for row in report["branches"]]
    branch_names = {row["branch_id"]: row["branch_name"] for row in report["branches"]}
    records = []
    for model, kind in ((Sale, "فروش"), (Expense, "هزینه"), (CashMovement, "گردش صندوق")):
        rows = db.scalars(select(model).where(
            model.branch_id.in_(report_branch_ids), model.created_at >= start_utc,
            model.created_at < end_utc)).all()
        for item in rows:
            stamp = item.created_at
            if stamp.tzinfo is None:
                stamp = stamp.replace(tzinfo=timezone.utc)
            local_stamp = stamp.astimezone(ZoneInfo("Asia/Tehran")).strftime("%Y-%m-%d %H:%M:%S")
            if isinstance(item, CashMovement):
                method = item.movement_type
            else:
                method = item.payment_method
            if isinstance(item, Expense):
                kind_label = f"هزینه - {item.category}"
            elif isinstance(item, CashMovement):
                kind_label = "واریز صندوق" if item.movement_type == "deposit" else "برداشت صندوق"
            else:
                kind_label = kind
            creator = db.get(User, item.created_by)
            records.append((stamp, [
                local_stamp, branch_names.get(item.branch_id, str(item.branch_id)),
                kind_label, method, item.amount_toman, item.description or "",
                creator.username if creator else "کاربر حذف‌شده", f"{kind}-{item.id}",
            ]))
    records.sort(key=lambda entry: (entry[0], entry[1][7]))
    for _, values in records:
        detail.append(values)
    for row in detail.iter_rows(min_row=3, min_col=5, max_col=5):
        row[0].number_format = '#,##0;[Red](#,##0)'
    for index, width in enumerate([22, 22, 22, 16, 20, 42, 22, 18], start=1):
        detail.column_dimensions[chr(64 + index)].width = width
    detail.freeze_panes = "A3"
    detail.auto_filter.ref = f"A2:H{max(2, detail.max_row)}"
    detail.page_setup.orientation = "landscape"
    detail.page_setup.paperSize = detail.PAPERSIZE_A4
    detail.page_setup.fitToWidth = 1
    detail.page_setup.fitToHeight = 0
    detail.sheet_properties.pageSetUpPr.fitToPage = True
    detail.print_title_rows = "1:2"

    output = BytesIO()
    workbook.save(output)
    output.seek(0)
    filename = f"mahdyar-financial-{start_date.isoformat()}-{end_date.isoformat()}.xlsx"
    return StreamingResponse(
        output,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
