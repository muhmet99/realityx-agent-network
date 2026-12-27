from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import DateTime, ForeignKey, Integer, String, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from auth import Base, User, current_user, get_db
from business import require_branch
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


class DeviceInput(BaseModel):
    branch_id: int = Field(ge=1, le=9)
    name: str = Field(min_length=2, max_length=120)
    model: str = Field(default="", max_length=120)
    serial_number: str = Field(default="", max_length=120)
    notes: str = Field(default="", max_length=500)


class RepairInput(BaseModel):
    description: str = Field(min_length=3, max_length=1000)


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


@router.get("/devices/{device_id}/repairs")
def list_repairs(device_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    device = db.get(Device, device_id)
    if device is None:
        raise HTTPException(status_code=404, detail="دستگاه پیدا نشد.")
    equipment_access(user, device.branch_id, db)
    rows = db.scalars(select(Repair).where(Repair.device_id == device_id)
                      .order_by(Repair.created_at.desc())).all()
    return {"repairs": [{"id": x.id, "description": x.description, "status": x.status,
                         "cost_toman": x.cost_toman, "technician_notes": x.technician_notes,
                         "created_at": x.created_at.isoformat(),
                         "completed_at": x.completed_at.isoformat() if x.completed_at else None}
                        for x in rows]}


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
