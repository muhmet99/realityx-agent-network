from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import Date, DateTime, ForeignKey, Integer, String, UniqueConstraint, select, func, update
from sqlalchemy.orm import Mapped, Session, mapped_column

from auth import AuditEvent, Base, User, current_user, get_db
from business import InventoryItem, InventoryMovement, current_cash_on_hand, require_branch, require_open_cash_session
from accounting import post_source_journal

router = APIRouter(prefix="/v1", tags=["equipment"])


class Device(Base):
    __tablename__ = "devices"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    model: Mapped[str] = mapped_column(String(120), default="")
    serial_number: Mapped[str] = mapped_column(String(120), default="")
    status: Mapped[str] = mapped_column(String(24), default="active")
    notes: Mapped[str] = mapped_column(String(500), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class DeviceMaintenancePlan(Base):
    __tablename__ = "device_maintenance_plans"
    __table_args__ = (UniqueConstraint("device_id", name="uq_maintenance_plan_device"),)
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    device_id: Mapped[int] = mapped_column(ForeignKey("devices.id"), index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    interval_days: Mapped[int] = mapped_column(Integer)
    next_due_date: Mapped[date] = mapped_column(Date, index=True)
    instructions: Mapped[str] = mapped_column(String(1000), default="")
    active: Mapped[bool] = mapped_column(default=True, index=True)
    updated_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class MaintenanceRecord(Base):
    __tablename__ = "device_maintenance_records"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    plan_id: Mapped[int] = mapped_column(ForeignKey("device_maintenance_plans.id"), index=True)
    device_id: Mapped[int] = mapped_column(ForeignKey("devices.id"), index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    completed_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    notes: Mapped[str] = mapped_column(String(1000), default="")
    completed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    next_due_date: Mapped[date] = mapped_column(Date)


class Repair(Base):
    __tablename__ = "device_repairs"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    device_id: Mapped[int] = mapped_column(ForeignKey("devices.id"), index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    description: Mapped[str] = mapped_column(String(1000))
    status: Mapped[str] = mapped_column(String(20), default="open")
    cost_toman: Mapped[int] = mapped_column(Integer, default=0)
    technician_notes: Mapped[str] = mapped_column(String(1000), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class RepairPart(Base):
    __tablename__ = "repair_parts"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    repair_id: Mapped[int] = mapped_column(ForeignKey("device_repairs.id"), index=True)
    inventory_item_id: Mapped[int] = mapped_column(ForeignKey("inventory_items.id"), index=True)
    item_name: Mapped[str] = mapped_column(String(120))
    unit: Mapped[str] = mapped_column(String(24), default="عدد")
    quantity: Mapped[int] = mapped_column(Integer)
    returned_quantity: Mapped[int] = mapped_column(Integer, default=0)
    unit_cost_toman: Mapped[int] = mapped_column(Integer)
    total_cost_toman: Mapped[int] = mapped_column(Integer)
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class RepairPartReturn(Base):
    __tablename__ = "repair_part_returns"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    repair_part_id: Mapped[int] = mapped_column(ForeignKey("repair_parts.id"), index=True)
    quantity: Mapped[int] = mapped_column(Integer)
    unit_cost_toman: Mapped[int] = mapped_column(Integer)
    total_cost_toman: Mapped[int] = mapped_column(Integer)
    returned_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class DeviceInput(BaseModel):
    branch_id: int = Field(ge=1, le=9)
    name: str = Field(min_length=2, max_length=120)
    model: str = Field(default="", max_length=120)
    serial_number: str = Field(default="", max_length=120)
    notes: str = Field(default="", max_length=500)


class MaintenancePlanInput(BaseModel):
    interval_days: int = Field(ge=1, le=3650)
    next_due_date: date
    instructions: str = Field(default="", max_length=1000)


class MaintenanceCompleteInput(BaseModel):
    notes: str = Field(default="", max_length=1000)


class RepairInput(BaseModel):
    description: str = Field(min_length=3, max_length=1000)


class RepairPartInput(BaseModel):
    inventory_item_id: int = Field(gt=0)
    quantity: int = Field(gt=0, le=100_000)


class RepairPartReturnInput(BaseModel):
    quantity: int = Field(gt=0, le=100_000)


class RepairUpdate(BaseModel):
    status: Literal["open", "in_progress", "completed", "cancelled"]
    cost_toman: int | None = Field(default=None, ge=0, le=1_000_000_000_000)
    technician_notes: str = Field(default="", max_length=1000)
    payment_method: Literal["cash", "card", "credit"] = "credit"


def equipment_access(user: User, branch_id: int, db: Session):
    require_branch(user, branch_id, db)
    if user.role not in {"owner", "branch_manager", "accountant", "technician"}:
        raise HTTPException(status_code=403, detail="دسترسی به تجهیزات برای نقش شما مجاز نیست.")


@router.get("/devices")
def list_devices(branch_id: int = Query(ge=1, le=9),
                 user: User = Depends(current_user), db: Session = Depends(get_db)):
    equipment_access(user, branch_id, db)
    rows = db.scalars(select(Device).where(Device.branch_id == branch_id).order_by(Device.name)).all()
    return {"devices": [{"id": x.id, "branch_id": x.branch_id, "name": x.name,
                         "model": x.model, "serial_number": x.serial_number,
                         "status": x.status, "notes": x.notes} for x in rows]}


@router.post("/devices", status_code=201)
def create_device(data: DeviceInput, user: User = Depends(current_user), db: Session = Depends(get_db)):
    equipment_access(user, data.branch_id, db)
    if user.role not in {"owner", "branch_manager"}:
        raise HTTPException(status_code=403, detail="ثبت دستگاه جدید فقط برای مالک یا مدیر شعبه مجاز است.")
    row = Device(branch_id=data.branch_id, name=data.name.strip(), model=data.model.strip(),
                 serial_number=data.serial_number.strip(), notes=data.notes.strip())
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"id": row.id, "branch_id": row.branch_id, "name": row.name, "status": row.status}


@router.get("/maintenance/due")
def list_due_maintenance(branch_id: int = Query(ge=1, le=9),
                          through_date: date | None = None,
                          user: User = Depends(current_user), db: Session = Depends(get_db)):
    equipment_access(user, branch_id, db)
    cutoff = through_date or (datetime.now(ZoneInfo("Asia/Tehran")).date() + timedelta(days=30))
    rows = db.execute(select(DeviceMaintenancePlan, Device.name).join(
        Device, Device.id == DeviceMaintenancePlan.device_id).where(
        DeviceMaintenancePlan.branch_id == branch_id,
        DeviceMaintenancePlan.active.is_(True),
        DeviceMaintenancePlan.next_due_date <= cutoff
    ).order_by(DeviceMaintenancePlan.next_due_date, Device.name)).all()
    return {"branch_id": branch_id, "through_date": cutoff.isoformat(),
        "plans": [{"id": plan.id, "device_id": plan.device_id, "device_name": name,
            "interval_days": plan.interval_days, "next_due_date": plan.next_due_date.isoformat(),
            "overdue": plan.next_due_date < datetime.now(ZoneInfo("Asia/Tehran")).date(),
            "instructions": plan.instructions} for plan, name in rows]}


@router.get("/devices/{device_id}/maintenance")
def get_device_maintenance(device_id: int, user: User = Depends(current_user),
                           db: Session = Depends(get_db)):
    device = db.get(Device, device_id)
    if device is None:
        raise HTTPException(status_code=404, detail="دستگاه پیدا نشد.")
    equipment_access(user, device.branch_id, db)
    plan = db.scalar(select(DeviceMaintenancePlan).where(
        DeviceMaintenancePlan.device_id == device_id))
    records = db.scalars(select(MaintenanceRecord).where(
        MaintenanceRecord.device_id == device_id)
        .order_by(MaintenanceRecord.completed_at.desc()).limit(50)).all()
    return {"device_id": device_id,
        "plan": None if plan is None else {"id": plan.id, "interval_days": plan.interval_days,
            "next_due_date": plan.next_due_date.isoformat(), "instructions": plan.instructions,
            "active": plan.active},
        "records": [{"id": row.id, "notes": row.notes,
            "completed_at": row.completed_at.isoformat(),
            "next_due_date": row.next_due_date.isoformat()} for row in records]}


@router.put("/devices/{device_id}/maintenance-plan")
def set_maintenance_plan(device_id: int, data: MaintenancePlanInput,
                         user: User = Depends(current_user), db: Session = Depends(get_db)):
    device = db.get(Device, device_id)
    if device is None:
        raise HTTPException(status_code=404, detail="دستگاه پیدا نشد.")
    equipment_access(user, device.branch_id, db)
    if user.role not in {"owner", "branch_manager", "technician"}:
        raise HTTPException(status_code=403, detail="تنظیم برنامه سرویس برای نقش شما مجاز نیست.")
    plan = db.scalar(select(DeviceMaintenancePlan).where(
        DeviceMaintenancePlan.device_id == device_id).with_for_update())
    if plan is None:
        plan = DeviceMaintenancePlan(device_id=device_id, branch_id=device.branch_id,
            interval_days=data.interval_days, next_due_date=data.next_due_date,
            instructions=data.instructions.strip(), updated_by=user.id)
        db.add(plan)
    else:
        plan.interval_days = data.interval_days
        plan.next_due_date = data.next_due_date
        plan.instructions = data.instructions.strip()
        plan.active = True
        plan.updated_by = user.id
        plan.updated_at = datetime.now(timezone.utc)
    db.add(AuditEvent(actor_user_id=user.id, action="device_maintenance_plan_updated"))
    db.commit()
    return {"id": plan.id, "device_id": device_id, "interval_days": plan.interval_days,
        "next_due_date": plan.next_due_date.isoformat(), "active": plan.active}


@router.post("/devices/{device_id}/maintenance/complete", status_code=201)
def complete_maintenance(device_id: int, data: MaintenanceCompleteInput,
                         user: User = Depends(current_user), db: Session = Depends(get_db)):
    device = db.get(Device, device_id)
    if device is None:
        raise HTTPException(status_code=404, detail="دستگاه پیدا نشد.")
    equipment_access(user, device.branch_id, db)
    if user.role not in {"owner", "branch_manager", "technician"}:
        raise HTTPException(status_code=403, detail="ثبت سرویس دوره‌ای برای نقش شما مجاز نیست.")
    plan = db.scalar(select(DeviceMaintenancePlan).where(
        DeviceMaintenancePlan.device_id == device_id,
        DeviceMaintenancePlan.active.is_(True)).with_for_update())
    if plan is None:
        raise HTTPException(status_code=409, detail="برای این دستگاه برنامه سرویس فعال ثبت نشده است.")
    today = datetime.now(ZoneInfo("Asia/Tehran")).date()
    next_due = max(plan.next_due_date, today) + timedelta(days=plan.interval_days)
    row = MaintenanceRecord(plan_id=plan.id, device_id=device_id,
        branch_id=device.branch_id, completed_by=user.id,
        notes=data.notes.strip(), next_due_date=next_due)
    db.add(row)
    plan.next_due_date = next_due
    plan.updated_by = user.id
    plan.updated_at = datetime.now(timezone.utc)
    db.add(AuditEvent(actor_user_id=user.id, action="device_maintenance_completed"))
    db.commit()
    return {"id": row.id, "device_id": device_id,
        "completed_at": row.completed_at.isoformat(), "next_due_date": next_due.isoformat()}


@router.get("/devices/{device_id}/repairs")
def list_repairs(device_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    device = db.get(Device, device_id)
    if device is None:
        raise HTTPException(status_code=404, detail="دستگاه پیدا نشد.")
    equipment_access(user, device.branch_id, db)
    rows = db.scalars(select(Repair).where(Repair.device_id == device_id)
                      .order_by(Repair.created_at.desc())).all()
    result = []
    for row in rows:
        parts = db.scalars(select(RepairPart).where(RepairPart.repair_id == row.id)).all()
        parts_cost = 0
        parts_payload = []
        for part in parts:
            returns = db.scalars(select(RepairPartReturn).where(
                RepairPartReturn.repair_part_id == part.id)).all()
            returned_quantity = part.returned_quantity
            returned_cost = sum(item.total_cost_toman for item in returns)
            net_part_cost = part.total_cost_toman - returned_cost
            parts_cost += net_part_cost
            parts_payload.append({"id": part.id, "item_name": part.item_name,
                "quantity": part.quantity, "returned_quantity": returned_quantity,
                "remaining_quantity": part.quantity - returned_quantity, "unit": part.unit,
                "unit_cost_toman": part.unit_cost_toman, "total_cost_toman": part.total_cost_toman,
                "returned_cost_toman": returned_cost, "net_cost_toman": net_part_cost,
                "returns": [{"id": item.id, "quantity": item.quantity,
                    "total_cost_toman": item.total_cost_toman,
                    "created_at": item.created_at.isoformat()} for item in returns]})
        result.append({"id": row.id, "description": row.description, "status": row.status,
            "cost_toman": row.cost_toman, "parts_cost_toman": parts_cost,
            "total_cost_toman": row.cost_toman + parts_cost,
            "parts": parts_payload,
            "technician_notes": row.technician_notes,
            "created_at": row.created_at.isoformat(),
            "completed_at": row.completed_at.isoformat() if row.completed_at else None})
    return {"repairs": result}


@router.post("/repairs/{repair_id}/parts", status_code=201)
def consume_repair_part(repair_id: int, data: RepairPartInput,
                        user: User = Depends(current_user), db: Session = Depends(get_db)):
    repair = db.scalar(select(Repair).where(Repair.id == repair_id).with_for_update())
    if repair is None:
        raise HTTPException(status_code=404, detail="درخواست تعمیر پیدا نشد.")
    equipment_access(user, repair.branch_id, db)
    if user.role not in {"owner", "branch_manager", "technician"}:
        raise HTTPException(status_code=403, detail="ثبت مصرف قطعه برای نقش شما مجاز نیست.")
    if repair.status in {"completed", "cancelled"}:
        raise HTTPException(status_code=409, detail="برای تعمیر نهایی‌شده امکان ثبت قطعه جدید وجود ندارد.")
    item = db.scalar(select(InventoryItem).where(
        InventoryItem.id == data.inventory_item_id,
        InventoryItem.branch_id == repair.branch_id).with_for_update())
    if item is None:
        raise HTTPException(status_code=404, detail="قطعه در انبار همین شعبه پیدا نشد.")
    if item.quantity < data.quantity:
        raise HTTPException(status_code=409, detail="موجودی قطعه برای این تعمیر کافی نیست.")
    if item.average_unit_cost_toman <= 0:
        raise HTTPException(status_code=409, detail="بهای میانگین قطعه ثبت نشده؛ ابتدا خرید دارای قیمت را دریافت کنید.")
    total = item.average_unit_cost_toman * data.quantity
    now = datetime.now(timezone.utc)
    row = RepairPart(repair_id=repair.id, inventory_item_id=item.id,
        item_name=item.name, unit=item.unit, quantity=data.quantity,
        unit_cost_toman=item.average_unit_cost_toman,
        total_cost_toman=total, created_by=user.id)
    db.add(row)
    db.flush()
    if repair.status == "open":
        repair.status = "in_progress"
    item.quantity -= data.quantity
    if item.quantity == 0:
        item.average_unit_cost_toman = 0
    item.updated_at = now
    db.add(InventoryMovement(item_id=item.id, branch_id=repair.branch_id,
        created_by=user.id, movement_type="out", quantity=data.quantity,
        description=f"مصرف قطعه برای تعمیر #{repair.id}"))
    post_source_journal(db, branch_id=repair.branch_id,
        entry_date=now.astimezone(ZoneInfo("Asia/Tehran")).date(),
        description=f"مصرف قطعات تعمیر #{repair.id}",
        created_by=user.id, source_key=f"repair-part:{row.id}",
        lines=[("5100", "هزینه قطعات تعمیر", total, 0),
               ("1100", "کاهش موجودی قطعات", 0, total)])
    db.add(AuditEvent(actor_user_id=user.id, action="repair_part_consumed"))
    db.commit()
    return {"id": row.id, "repair_id": repair.id, "item_name": row.item_name,
        "quantity": row.quantity, "unit": row.unit, "unit_cost_toman": row.unit_cost_toman,
        "total_cost_toman": row.total_cost_toman, "remaining_quantity": item.quantity}


@router.post("/repairs/{repair_id}/parts/{repair_part_id}/return", status_code=201)
def return_repair_part(repair_id: int, repair_part_id: int, data: RepairPartReturnInput,
                       user: User = Depends(current_user), db: Session = Depends(get_db)):
    repair = db.scalar(select(Repair).where(Repair.id == repair_id).with_for_update())
    if repair is None:
        raise HTTPException(status_code=404, detail="درخواست تعمیر پیدا نشد.")
    equipment_access(user, repair.branch_id, db)
    if user.role not in {"owner", "branch_manager", "technician"}:
        raise HTTPException(status_code=403, detail="ثبت برگشت قطعه برای نقش شما مجاز نیست.")
    part = db.scalar(select(RepairPart).where(
        RepairPart.id == repair_part_id, RepairPart.repair_id == repair.id).with_for_update())
    if part is None:
        raise HTTPException(status_code=404, detail="قطعه مصرف‌شده در این تعمیر پیدا نشد.")
    remaining = part.quantity - part.returned_quantity
    if data.quantity > remaining:
        raise HTTPException(status_code=409, detail="تعداد برگشتی از قطعات مصرف‌شده و برگشت‌نخورده بیشتر است.")
    changed = db.execute(update(RepairPart).where(
        RepairPart.id == part.id,
        RepairPart.returned_quantity + data.quantity <= RepairPart.quantity
    ).values(returned_quantity=RepairPart.returned_quantity + data.quantity))
    if changed.rowcount != 1:
        db.rollback()
        raise HTTPException(status_code=409, detail="مقدار برگشتی هم‌زمان توسط کاربر دیگری تغییر کرده است.")
    item = db.scalar(select(InventoryItem).where(
        InventoryItem.id == part.inventory_item_id,
        InventoryItem.branch_id == repair.branch_id).with_for_update())
    if item is None:
        raise HTTPException(status_code=404, detail="قلم انبار مربوط به قطعه پیدا نشد.")
    new_quantity = item.quantity + data.quantity
    previous_value = item.quantity * item.average_unit_cost_toman
    returned_value = data.quantity * part.unit_cost_toman
    item.quantity = new_quantity
    item.average_unit_cost_toman = (previous_value + returned_value) // new_quantity
    now = datetime.now(timezone.utc)
    item.updated_at = now
    total = data.quantity * part.unit_cost_toman
    row = RepairPartReturn(repair_part_id=part.id, quantity=data.quantity,
        unit_cost_toman=part.unit_cost_toman, total_cost_toman=total, returned_by=user.id)
    db.add(row)
    db.flush()
    db.add(InventoryMovement(item_id=item.id, branch_id=repair.branch_id,
        created_by=user.id, movement_type="in", quantity=data.quantity,
        description=f"برگشت قطعه استفاده‌نشده از تعمیر #{repair.id}"))
    post_source_journal(db, branch_id=repair.branch_id,
        entry_date=now.astimezone(ZoneInfo("Asia/Tehran")).date(),
        description=f"برگشت قطعه از تعمیر #{repair.id}",
        created_by=user.id, source_key=f"repair-part-return:{row.id}",
        lines=[("1100", "بازگشت قطعه به موجودی", total, 0),
               ("5100", "کاهش هزینه قطعات تعمیر", 0, total)])
    db.add(AuditEvent(actor_user_id=user.id, action="repair_part_returned"))
    db.commit()
    return {"id": row.id, "repair_part_id": part.id, "returned_quantity": data.quantity,
        "remaining_quantity": remaining - data.quantity, "item_quantity": item.quantity,
        "total_cost_toman": total}


@router.post("/devices/{device_id}/repairs", status_code=201)
def create_repair(device_id: int, data: RepairInput,
                  user: User = Depends(current_user), db: Session = Depends(get_db)):
    device = db.get(Device, device_id)
    if device is None:
        raise HTTPException(status_code=404, detail="دستگاه پیدا نشد.")
    equipment_access(user, device.branch_id, db)
    if user.role not in {"owner", "branch_manager", "technician"}:
        raise HTTPException(status_code=403, detail="ثبت درخواست تعمیر مجاز نیست.")
    row = Repair(device_id=device.id, branch_id=device.branch_id, created_by=user.id,
                 description=data.description.strip())
    device.status = "maintenance"
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"id": row.id, "device_id": row.device_id, "status": row.status}


@router.patch("/repairs/{repair_id}")
def update_repair(repair_id: int, data: RepairUpdate,
                  user: User = Depends(current_user), db: Session = Depends(get_db)):
    row = db.get(Repair, repair_id)
    if row is None:
        raise HTTPException(status_code=404, detail="درخواست تعمیر پیدا نشد.")
    equipment_access(user, row.branch_id, db)
    if user.role not in {"owner", "branch_manager", "technician"}:
        raise HTTPException(status_code=403, detail="به‌روزرسانی تعمیر مجاز نیست.")
    if row.status in {"completed", "cancelled"}:
        raise HTTPException(status_code=409, detail="درخواست نهایی‌شده قابل ویرایش نیست.")
    effective_cost = data.cost_toman if user.role in {"owner", "branch_manager", "accountant"} and data.cost_toman is not None else row.cost_toman
    if data.status == "completed" and data.payment_method == "cash" and effective_cost > 0:
        require_open_cash_session(row.branch_id, db)
        if effective_cost > current_cash_on_hand(row.branch_id, db):
            raise HTTPException(status_code=409, detail="موجودی نقدی صندوق برای پرداخت هزینه تعمیر کافی نیست.")
    row.status = data.status
    # Technicians may update repair progress and notes, but cannot alter the
    # financial cost. Only owner, branch manager, and accountant can set it.
    if user.role in {"owner", "branch_manager", "accountant"} and data.cost_toman is not None:
        row.cost_toman = data.cost_toman
    row.technician_notes = data.technician_notes.strip()
    if data.status == "completed":
        row.completed_at = datetime.now(timezone.utc)
        if row.cost_toman > 0:
            payment_account = {"cash": "1000", "card": "1010", "credit": "2000"}[data.payment_method]
            post_source_journal(db, branch_id=row.branch_id,
                entry_date=row.completed_at.astimezone(ZoneInfo("Asia/Tehran")).date(),
                description=f"ثبت هزینه تعمیر دستگاه - درخواست #{row.id}",
                created_by=user.id, source_key=f"repair:{row.id}", lines=[
                    ("5100", "هزینه تعمیرات دستگاه", row.cost_toman, 0),
                    (payment_account, "پرداخت/بدهی تعمیرکار", 0, row.cost_toman),
                ])
        device = db.get(Device, row.device_id)
        other_open = db.scalar(select(Repair.id).where(
            Repair.device_id == row.device_id, Repair.id != row.id,
            Repair.status.in_(["open", "in_progress"])).limit(1))
        if device and other_open is None:
            device.status = "active"
    elif data.status == "cancelled":
        device = db.get(Device, row.device_id)
        other_open = db.scalar(select(Repair.id).where(
            Repair.device_id == row.device_id, Repair.id != row.id,
            Repair.status.in_(["open", "in_progress"])).limit(1))
        if device and other_open is None:
            device.status = "active"
    db.commit()
    return {"id": row.id, "status": row.status, "cost_toman": row.cost_toman,
            "completed_at": row.completed_at.isoformat() if row.completed_at else None}
