from datetime import datetime, timezone
from typing import List

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import DateTime, ForeignKey, Integer, String, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from auth import Base, User, current_user, get_db
from accounting import post_source_journal
from zoneinfo import ZoneInfo
from business import InventoryItem, InventoryMovement, require_branch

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


class PurchaseInput(BaseModel):
    branch_id: int = Field(ge=1, le=9)
    supplier_id: int = Field(gt=0)
    notes: str = Field(default="", max_length=500)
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
        result.append({"id": purchase.id, "supplier_name": supplier.name if supplier else "",
                       "status": purchase.status, "total_toman": purchase.total_toman,
                       "created_at": purchase.created_at.isoformat(),
                       "received_at": purchase.received_at.isoformat() if purchase.received_at else None})
    return {"purchases": result}


@router.get("/purchases/{purchase_id}")
def get_purchase(purchase_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    purchase = db.get(Purchase, purchase_id)
    if purchase is None:
        raise HTTPException(status_code=404, detail="خرید پیدا نشد.")
    purchasing_access(user, purchase.branch_id, db)
    supplier = db.get(Supplier, purchase.supplier_id)
    lines = db.scalars(select(PurchaseLine).where(PurchaseLine.purchase_id == purchase.id)
                       .order_by(PurchaseLine.id)).all()
    return {"id": purchase.id, "branch_id": purchase.branch_id,
            "supplier_id": purchase.supplier_id, "supplier_name": supplier.name if supplier else "",
            "status": purchase.status, "total_toman": purchase.total_toman,
            "notes": purchase.notes,
            "lines": [{"id": x.id, "item_name": x.item_name, "unit": x.unit,
                       "quantity": x.quantity, "unit_cost_toman": x.unit_cost_toman,
                       "line_total_toman": x.line_total_toman} for x in lines]}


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
        item.quantity += line.quantity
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
