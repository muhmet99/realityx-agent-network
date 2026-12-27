from datetime import date, datetime, timezone
from math import asin, cos, radians, sin, sqrt
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import Date, DateTime, Float, ForeignKey, Integer, String, UniqueConstraint, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from auth import AuditEvent, Base, User, current_user, get_db
from business import Branch, require_branch, permitted_branch_ids

router = APIRouter(prefix="/v1", tags=["attendance"])


class BranchGeofence(Base):
    __tablename__ = "branch_geofences"
    __table_args__ = (UniqueConstraint("branch_id", name="uq_geofence_branch"),)
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    latitude: Mapped[float] = mapped_column(Float)
    longitude: Mapped[float] = mapped_column(Float)
    radius_m: Mapped[int] = mapped_column(Integer, default=150)
    enabled: Mapped[bool] = mapped_column(default=True)


class AttendanceEvent(Base):
    __tablename__ = "attendance_events"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    event_type: Mapped[str] = mapped_column(String(12))
    latitude: Mapped[float] = mapped_column(Float)
    longitude: Mapped[float] = mapped_column(Float)
    accuracy_m: Mapped[float] = mapped_column(Float)
    distance_m: Mapped[float] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), index=True)


class GeofenceInput(BaseModel):
    branch_id: int = Field(ge=1, le=9)
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    radius_m: int = Field(default=150, ge=30, le=1000)
    enabled: bool = True


class AttendanceInput(BaseModel):
    branch_id: int = Field(ge=1, le=9)
    event_type: Literal["check_in", "check_out"]
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    accuracy_m: float = Field(gt=0, le=100)


def distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    earth_radius = 6_371_000
    dlat, dlon = radians(lat2 - lat1), radians(lon2 - lon1)
    value = sin(dlat / 2) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(dlon / 2) ** 2
    return 2 * earth_radius * asin(sqrt(value))


@router.put("/attendance/geofence")
def set_geofence(data: GeofenceInput, user: User = Depends(current_user),
                 db: Session = Depends(get_db)):
    if user.role != "owner":
        raise HTTPException(status_code=403, detail="تنظیم محدوده حضور فقط برای مالک مجاز است.")
    require_branch(user, data.branch_id, db)
    row = db.scalar(select(BranchGeofence).where(BranchGeofence.branch_id == data.branch_id))
    if row is None:
        row = BranchGeofence(branch_id=data.branch_id, latitude=data.latitude,
                             longitude=data.longitude, radius_m=data.radius_m, enabled=data.enabled)
        db.add(row)
    else:
        row.latitude, row.longitude = data.latitude, data.longitude
        row.radius_m, row.enabled = data.radius_m, data.enabled
    db.commit()
    return {"branch_id": row.branch_id, "radius_m": row.radius_m, "enabled": row.enabled}


@router.post("/attendance/events", status_code=201)
def record_attendance(data: AttendanceInput, user: User = Depends(current_user),
                      db: Session = Depends(get_db)):
    require_branch(user, data.branch_id, db)
    if user.role not in {"staff", "technician", "branch_manager"}:
        raise HTTPException(status_code=403, detail="ثبت حضور برای نقش شما مجاز نیست.")
    geofence = db.scalar(select(BranchGeofence).where(
        BranchGeofence.branch_id == data.branch_id, BranchGeofence.enabled.is_(True)))
    if geofence is None:
        raise HTTPException(status_code=409, detail="محدوده حضور این شعبه هنوز تنظیم نشده است.")
    distance = distance_m(data.latitude, data.longitude, geofence.latitude, geofence.longitude)
    if data.accuracy_m > min(100, max(15, geofence.radius_m / 2)):
        raise HTTPException(status_code=422, detail="دقت GPS کافی نیست؛ چند لحظه بعد دوباره موقعیت را ثبت کنید.")
    if distance + data.accuracy_m > geofence.radius_m:
        raise HTTPException(status_code=403, detail="با درنظرگرفتن خطای GPS، موقعیت شما داخل محدوده مجاز شعبه تأیید نمی‌شود.")
    last = db.scalar(select(AttendanceEvent).where(
        AttendanceEvent.user_id == user.id, AttendanceEvent.branch_id == data.branch_id)
        .order_by(AttendanceEvent.created_at.desc(), AttendanceEvent.id.desc()).limit(1))
    if data.event_type == "check_in" and last and last.event_type == "check_in":
        raise HTTPException(status_code=409, detail="برای این شعبه ورود باز دارید؛ ابتدا خروج را ثبت کنید.")
    if data.event_type == "check_out" and (last is None or last.event_type != "check_in"):
        raise HTTPException(status_code=409, detail="برای این شعبه ورود فعالی ثبت نشده است.")
    row = AttendanceEvent(user_id=user.id, branch_id=data.branch_id,
                          event_type=data.event_type, latitude=data.latitude,
                          longitude=data.longitude, accuracy_m=data.accuracy_m,
                          distance_m=round(distance, 1))
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"id": row.id, "branch_id": row.branch_id, "event_type": row.event_type,
            "distance_m": row.distance_m, "server_time": row.created_at.isoformat()}


@router.get("/attendance/me")
def my_attendance(branch_id: int | None = Query(default=None, ge=1, le=9),
                  user: User = Depends(current_user), db: Session = Depends(get_db)):
    allowed = permitted_branch_ids(user)
    query = select(AttendanceEvent).where(AttendanceEvent.user_id == user.id)
    if branch_id is not None:
        require_branch(user, branch_id, db)
        query = query.where(AttendanceEvent.branch_id == branch_id)
    elif allowed is not None:
        query = query.where(AttendanceEvent.branch_id.in_(allowed))
    rows = db.scalars(query.order_by(AttendanceEvent.created_at.desc()).limit(100)).all()
    return {"events": [{"id": x.id, "branch_id": x.branch_id, "event_type": x.event_type,
                        "distance_m": x.distance_m, "server_time": x.created_at.isoformat()}
                       for x in rows]}


@router.get("/attendance/summary")
def attendance_summary(
    branch_id: int | None = Query(default=None, ge=1, le=9),
    limit: int = Query(default=200, ge=1, le=500),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    if user.role not in {"owner", "branch_manager"}:
        raise HTTPException(status_code=403, detail="گزارش حضور کارکنان برای نقش شما مجاز نیست.")
    allowed = permitted_branch_ids(user)
    query = select(AttendanceEvent, User.username, Branch.name).join(
        User, User.id == AttendanceEvent.user_id
    ).join(Branch, Branch.id == AttendanceEvent.branch_id)
    if branch_id is not None:
        require_branch(user, branch_id, db)
        query = query.where(AttendanceEvent.branch_id == branch_id)
    elif allowed is not None:
        query = query.where(AttendanceEvent.branch_id.in_(allowed))
    rows = db.execute(query.order_by(
        AttendanceEvent.created_at.desc(), AttendanceEvent.id.desc()
    ).limit(limit)).all()
    return {"events": [{
        "id": event.id, "user_id": event.user_id, "username": username,
        "branch_id": event.branch_id, "branch_name": branch_name,
        "event_type": event.event_type, "distance_m": event.distance_m,
        "accuracy_m": event.accuracy_m, "server_time": event.created_at.isoformat(),
    } for event, username, branch_name in rows]}


# Shift planning and leave workflow. These tables are created by the existing
# metadata bootstrap; production schema evolution will be handled separately
# by the migration rollout before deployment.
class ShiftAssignment(Base):
    __tablename__ = "shift_assignments"
    __table_args__ = (UniqueConstraint("user_id", "branch_id", "shift_date",
                                       name="uq_shift_user_branch_date"),)
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    shift_date: Mapped[date] = mapped_column(Date, index=True)
    starts_at: Mapped[str] = mapped_column(String(5))
    ends_at: Mapped[str] = mapped_column(String(5))
    note: Mapped[str] = mapped_column(String(300), default="")
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class LeaveRequest(Base):
    __tablename__ = "leave_requests"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    start_date: Mapped[date] = mapped_column(Date, index=True)
    end_date: Mapped[date] = mapped_column(Date)
    reason: Mapped[str] = mapped_column(String(1000))
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)
    reviewed_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    review_note: Mapped[str] = mapped_column(String(500), default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class ShiftInput(BaseModel):
    user_id: str = Field(min_length=1, max_length=36)
    branch_id: int = Field(ge=1, le=9)
    shift_date: date
    starts_at: str = Field(pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")
    ends_at: str = Field(pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")
    note: str = Field(default="", max_length=300)


class LeaveInput(BaseModel):
    branch_id: int = Field(ge=1, le=9)
    start_date: date
    end_date: date
    reason: str = Field(min_length=3, max_length=1000)

class LeaveReviewInput(BaseModel):
    status: Literal["approved", "rejected"]
    review_note: str = Field(default="", max_length=500)


def _attendance_manager(user: User, branch_id: int, db: Session):
    require_branch(user, branch_id, db)
    if user.role not in {"owner", "branch_manager"}:
        raise HTTPException(status_code=403, detail="مدیریت شیفت و مرخصی برای نقش شما مجاز نیست.")


@router.get("/attendance/staff")
def attendance_staff(branch_id: int = Query(ge=1, le=9),
                     user: User = Depends(current_user), db: Session = Depends(get_db)):
    _attendance_manager(user, branch_id, db)
    rows = db.scalars(select(User).where(User.is_active.is_(True)).order_by(User.username)).all()
    return {"staff": [{"id": employee.id, "username": employee.username,
        "role": employee.role, "branch_ids": [branch.id for branch in employee.branches]}
        for employee in rows if branch_id in {branch.id for branch in employee.branches}
        and employee.role != "owner"]}


@router.post("/attendance/shifts", status_code=201)
def create_shift(data: ShiftInput, user: User = Depends(current_user),
                 db: Session = Depends(get_db)):
    _attendance_manager(user, data.branch_id, db)
    if data.ends_at <= data.starts_at:
        raise HTTPException(status_code=422, detail="ساعت پایان شیفت باید بعد از ساعت شروع باشد.")
    employee = db.get(User, data.user_id)
    if employee is None or not employee.is_active:
        raise HTTPException(status_code=404, detail="کارمند فعال پیدا نشد.")
    if data.branch_id not in {branch.id for branch in employee.branches}:
        raise HTTPException(status_code=400, detail="کارمند به این شعبه تخصیص ندارد.")
    existing = db.scalar(select(ShiftAssignment).where(
        ShiftAssignment.user_id == data.user_id,
        ShiftAssignment.branch_id == data.branch_id,
        ShiftAssignment.shift_date == data.shift_date))
    if existing:
        raise HTTPException(status_code=409, detail="برای این کارمند در این روز شیفت ثبت شده است.")
    row = ShiftAssignment(user_id=data.user_id, branch_id=data.branch_id,
        shift_date=data.shift_date, starts_at=data.starts_at, ends_at=data.ends_at,
        note=data.note.strip(), created_by=user.id)
    db.add(row)
    db.add(AuditEvent(actor_user_id=user.id, action="attendance_shift_created",
                      target_user_id=data.user_id))
    db.commit()
    db.refresh(row)
    return {"id": row.id, "user_id": row.user_id, "branch_id": row.branch_id,
            "shift_date": row.shift_date.isoformat(), "starts_at": row.starts_at,
            "ends_at": row.ends_at, "note": row.note}


@router.get("/attendance/shifts")
def list_shifts(branch_id: int = Query(ge=1, le=9),
                start_date: date | None = None, end_date: date | None = None,
                user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_branch(user, branch_id, db)
    if user.role not in {"owner", "branch_manager"}:
        query = select(ShiftAssignment).where(
            ShiftAssignment.user_id == user.id, ShiftAssignment.branch_id == branch_id)
    else:
        query = select(ShiftAssignment).where(ShiftAssignment.branch_id == branch_id)
    if start_date:
        query = query.where(ShiftAssignment.shift_date >= start_date)
    if end_date:
        query = query.where(ShiftAssignment.shift_date <= end_date)
    if start_date and end_date and end_date < start_date:
        raise HTTPException(status_code=422, detail="بازه تاریخ نامعتبر است.")
    rows = db.scalars(query.order_by(ShiftAssignment.shift_date, ShiftAssignment.starts_at)
                      .limit(500)).all()
    return {"shifts": [{"id": x.id, "user_id": x.user_id,
        "username": (db.get(User, x.user_id).username if db.get(User, x.user_id) else ""),
        "branch_id": x.branch_id, "shift_date": x.shift_date.isoformat(),
        "starts_at": x.starts_at, "ends_at": x.ends_at, "note": x.note} for x in rows]}


@router.post("/attendance/leaves", status_code=201)
def request_leave(data: LeaveInput, user: User = Depends(current_user),
                  db: Session = Depends(get_db)):
    require_branch(user, data.branch_id, db)
    if user.role not in {"staff", "technician", "branch_manager"}:
        raise HTTPException(status_code=403, detail="ثبت درخواست مرخصی برای نقش شما مجاز نیست.")
    if data.end_date < data.start_date:
        raise HTTPException(status_code=422, detail="تاریخ پایان مرخصی نمی‌تواند قبل از شروع باشد.")
    overlap = db.scalar(select(LeaveRequest.id).where(
        LeaveRequest.user_id == user.id, LeaveRequest.branch_id == data.branch_id,
        LeaveRequest.status.in_(["pending", "approved"]),
        LeaveRequest.start_date <= data.end_date,
        LeaveRequest.end_date >= data.start_date).limit(1))
    if overlap is not None:
        raise HTTPException(status_code=409, detail="برای این بازه درخواست مرخصی فعال یا تأییدشده دارید.")
    row = LeaveRequest(user_id=user.id, branch_id=data.branch_id,
        start_date=data.start_date, end_date=data.end_date, reason=data.reason.strip())
    db.add(row)
    db.add(AuditEvent(actor_user_id=user.id, action="leave_requested"))
    db.commit()
    db.refresh(row)
    return {"id": row.id, "status": row.status, "start_date": row.start_date.isoformat(),
            "end_date": row.end_date.isoformat()}


@router.get("/attendance/leaves")
def list_leaves(branch_id: int | None = Query(default=None, ge=1, le=9),
                status: Literal["pending", "approved", "rejected"] | None = None,
                user: User = Depends(current_user), db: Session = Depends(get_db)):
    query = select(LeaveRequest)
    if user.role in {"owner", "branch_manager"}:
        if branch_id is not None:
            require_branch(user, branch_id, db)
            query = query.where(LeaveRequest.branch_id == branch_id)
        else:
            allowed = permitted_branch_ids(user)
            if allowed is not None:
                query = query.where(LeaveRequest.branch_id.in_(allowed))
    else:
        if branch_id is not None:
            require_branch(user, branch_id, db)
        query = query.where(LeaveRequest.user_id == user.id)
        if branch_id is not None:
            query = query.where(LeaveRequest.branch_id == branch_id)
    if status:
        query = query.where(LeaveRequest.status == status)
    rows = db.scalars(query.order_by(LeaveRequest.created_at.desc()).limit(300)).all()
    return {"leaves": [{"id": x.id, "user_id": x.user_id,
        "username": (db.get(User, x.user_id).username if db.get(User, x.user_id) else ""),
        "branch_id": x.branch_id, "start_date": x.start_date.isoformat(),
        "end_date": x.end_date.isoformat(), "reason": x.reason,
        "status": x.status, "review_note": x.review_note,
        "created_at": x.created_at.isoformat()} for x in rows]}


@router.patch("/attendance/leaves/{leave_id}")
def review_leave(leave_id: int, data: LeaveReviewInput,
                 user: User = Depends(current_user), db: Session = Depends(get_db)):
    row = db.get(LeaveRequest, leave_id)
    if row is None:
        raise HTTPException(status_code=404, detail="درخواست مرخصی پیدا نشد.")
    _attendance_manager(user, row.branch_id, db)
    if row.status != "pending":
        raise HTTPException(status_code=409, detail="این درخواست قبلاً بررسی شده است.")
    row.status = data.status
    row.reviewed_by = user.id
    row.reviewed_at = datetime.now(timezone.utc)
    row.review_note = data.review_note.strip()
    db.add(AuditEvent(actor_user_id=user.id, action=f"leave_{data.status}",
                      target_user_id=row.user_id))
    db.commit()
    return {"id": row.id, "status": row.status,
            "reviewed_at": row.reviewed_at.isoformat(), "review_note": row.review_note}
