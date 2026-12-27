from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo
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


@router.get("/attendance/timesheet")
def attendance_timesheet(
    start_date: date = Query(),
    end_date: date = Query(),
    branch_id: int = Query(ge=1, le=9),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    if user.role not in {"owner", "branch_manager", "accountant"}:
        raise HTTPException(status_code=403, detail="گزارش کارکرد برای نقش شما مجاز نیست.")
    require_branch(user, branch_id, db)
    if end_date < start_date or (end_date - start_date).days > 30:
        raise HTTPException(status_code=422, detail="بازه گزارش باید بین ۱ تا ۳۱ روز باشد.")
    zone = ZoneInfo("Asia/Tehran")
    start_utc = datetime.combine(start_date, time.min, tzinfo=zone).astimezone(timezone.utc)
    end_utc = datetime.combine(end_date + timedelta(days=1),
                               time.min, tzinfo=zone).astimezone(timezone.utc)
    event_rows = db.execute(select(AttendanceEvent, User.username).join(
        User, User.id == AttendanceEvent.user_id).where(
        AttendanceEvent.branch_id == branch_id,
        AttendanceEvent.created_at >= start_utc,
        AttendanceEvent.created_at < end_utc
    ).order_by(AttendanceEvent.created_at, AttendanceEvent.id)).all()
    grouped: dict[tuple[str, date], list[tuple[AttendanceEvent, str]]] = {}
    for event, username in event_rows:
        local_day = event.created_at.astimezone(zone).date()
        grouped.setdefault((event.user_id, local_day), []).append((event, username))
    shifts = db.scalars(select(ShiftAssignment).where(
        ShiftAssignment.branch_id == branch_id,
        ShiftAssignment.shift_date >= start_date,
        ShiftAssignment.shift_date <= end_date
    ).order_by(ShiftAssignment.shift_date, ShiftAssignment.user_id)).all()
    leave_rows = db.scalars(select(LeaveRequest).where(
        LeaveRequest.branch_id == branch_id, LeaveRequest.status == "approved",
        LeaveRequest.start_date <= end_date, LeaveRequest.end_date >= start_date)).all()
    approved_leave = {(row.user_id, day) for row in leave_rows
        for day in (start_date + timedelta(days=n)
                    for n in range((end_date - start_date).days + 1))
        if row.start_date <= day <= row.end_date}
    rows = []
    handled = set()
    for shift in shifts:
        key = (shift.user_id, shift.shift_date)
        handled.add(key)
        events = grouped.get(key, [])
        first_in = None
        last_out = None
        open_at = None
        worked = 0
        username = db.get(User, shift.user_id).username if db.get(User, shift.user_id) else ""
        for event, event_username in events:
            username = event_username
            stamp = event.created_at.astimezone(zone)
            if event.event_type == "check_in":
                if open_at is None:
                    open_at = stamp
                    if first_in is None:
                        first_in = stamp
            elif event.event_type == "check_out" and open_at is not None:
                minutes = max(0, int((stamp - open_at).total_seconds() // 60))
                worked += minutes
                last_out = stamp
                open_at = None
        planned_start = datetime.combine(shift.shift_date,
            time.fromisoformat(shift.starts_at), tzinfo=zone)
        planned_end = datetime.combine(shift.shift_date,
            time.fromisoformat(shift.ends_at), tzinfo=zone)
        planned = max(0, int((planned_end - planned_start).total_seconds() // 60))
        late = max(0, int((first_in - planned_start).total_seconds() // 60)) if first_in else 0
        early = max(0, int((planned_end - last_out).total_seconds() // 60)) if last_out else 0
        rows.append({"user_id": shift.user_id, "username": username,
            "branch_id": branch_id, "date": shift.shift_date.isoformat(),
            "scheduled_minutes": planned, "worked_minutes": worked,
            "late_minutes": late, "early_departure_minutes": early,
            "overtime_minutes": max(0, worked - planned),
            "status": "approved_leave" if key in approved_leave else (
                "incomplete" if open_at is not None else "present" if worked > 0 else "absent")})
    for key, events in grouped.items():
        if key in handled:
            continue
        user_id, day = key
        worked = 0
        open_at = None
        username = ""
        for event, username in events:
            stamp = event.created_at.astimezone(zone)
            if event.event_type == "check_in" and open_at is None:
                open_at = stamp
            elif event.event_type == "check_out" and open_at is not None:
                worked += max(0, int((stamp - open_at).total_seconds() // 60))
                open_at = None
        rows.append({"user_id": user_id, "username": username,
            "branch_id": branch_id, "date": day.isoformat(),
            "scheduled_minutes": 0, "worked_minutes": worked,
            "late_minutes": 0, "early_departure_minutes": 0,
            "overtime_minutes": 0,
            "status": "incomplete" if open_at is not None else "present" if worked else "absent"})
    rows.sort(key=lambda row: (row["date"], row["username"]))
    return {"branch_id": branch_id, "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(), "rows": rows,
        "totals": {"scheduled_minutes": sum(x["scheduled_minutes"] for x in rows),
            "worked_minutes": sum(x["worked_minutes"] for x in rows),
            "late_minutes": sum(x["late_minutes"] for x in rows),
            "early_departure_minutes": sum(x["early_departure_minutes"] for x in rows),
            "overtime_minutes": sum(x["overtime_minutes"] for x in rows)}}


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


class EmployeeCompensation(Base):
    __tablename__ = "employee_compensation"
    __table_args__ = (UniqueConstraint("user_id", "branch_id", name="uq_compensation_user_branch"),)
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    monthly_base_toman: Mapped[int] = mapped_column(Integer, default=0)
    fixed_allowance_toman: Mapped[int] = mapped_column(Integer, default=0)
    overtime_hourly_toman: Mapped[int] = mapped_column(Integer, default=0)
    late_hourly_deduction_toman: Mapped[int] = mapped_column(Integer, default=0)
    updated_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class PayrollRecord(Base):
    __tablename__ = "payroll_records"
    __table_args__ = (UniqueConstraint("user_id", "branch_id", "period", name="uq_payroll_user_branch_period"),)
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    period: Mapped[str] = mapped_column(String(7), index=True)
    monthly_base_toman: Mapped[int] = mapped_column(Integer)
    fixed_allowance_toman: Mapped[int] = mapped_column(Integer)
    overtime_minutes: Mapped[int] = mapped_column(Integer, default=0)
    overtime_pay_toman: Mapped[int] = mapped_column(Integer, default=0)
    late_minutes: Mapped[int] = mapped_column(Integer, default=0)
    late_deduction_toman: Mapped[int] = mapped_column(Integer, default=0)
    manual_deduction_toman: Mapped[int] = mapped_column(Integer, default=0)
    worked_minutes: Mapped[int] = mapped_column(Integer, default=0)
    scheduled_minutes: Mapped[int] = mapped_column(Integer, default=0)
    net_payable_toman: Mapped[int] = mapped_column(Integer)
    note: Mapped[str] = mapped_column(String(500), default="")
    status: Mapped[str] = mapped_column(String(12), default="draft", index=True)
    payment_method: Mapped[str | None] = mapped_column(String(12), nullable=True)
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    paid_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CompensationInput(BaseModel):
    user_id: str = Field(min_length=1, max_length=36)
    branch_id: int = Field(ge=1, le=9)
    monthly_base_toman: int = Field(ge=0, le=10_000_000_000)
    fixed_allowance_toman: int = Field(default=0, ge=0, le=1_000_000_000)
    overtime_hourly_toman: int = Field(default=0, ge=0, le=100_000_000)
    late_hourly_deduction_toman: int = Field(default=0, ge=0, le=100_000_000)


class PayrollCreateInput(BaseModel):
    user_id: str = Field(min_length=1, max_length=36)
    branch_id: int = Field(ge=1, le=9)
    period: str = Field(pattern=r"^\\d{4}-(0[1-9]|1[0-2])$")
    manual_deduction_toman: int = Field(default=0, ge=0, le=1_000_000_000)
    note: str = Field(default="", max_length=500)


class PayrollPaymentInput(BaseModel):
    payment_method: Literal["cash", "card"]


def _payroll_manager(user: User, branch_id: int, db: Session):
    require_branch(user, branch_id, db)
    if user.role not in {"owner", "accountant"}:
        raise HTTPException(status_code=403, detail="دسترسی حقوق و دستمزد فقط برای مالک و حسابدار مجاز است.")


def _payroll_dict(row: PayrollRecord, db: Session):
    employee = db.get(User, row.user_id)
    branch_row = db.get(Branch, row.branch_id)
    return {
        "id": row.id, "user_id": row.user_id,
        "username": employee.username if employee else "",
        "branch_id": row.branch_id, "branch_name": branch_row.name if branch_row else "",
        "period": row.period, "monthly_base_toman": row.monthly_base_toman,
        "fixed_allowance_toman": row.fixed_allowance_toman,
        "worked_minutes": row.worked_minutes, "scheduled_minutes": row.scheduled_minutes,
        "overtime_minutes": row.overtime_minutes, "overtime_pay_toman": row.overtime_pay_toman,
        "late_minutes": row.late_minutes, "late_deduction_toman": row.late_deduction_toman,
        "manual_deduction_toman": row.manual_deduction_toman,
        "net_payable_toman": row.net_payable_toman, "note": row.note,
        "status": row.status, "payment_method": row.payment_method,
        "created_at": row.created_at.isoformat(),
        "paid_at": row.paid_at.isoformat() if row.paid_at else None,
    }


@router.put("/payroll/compensation")
def set_compensation(data: CompensationInput, user: User = Depends(current_user),
                     db: Session = Depends(get_db)):
    _payroll_manager(user, data.branch_id, db)
    employee = db.get(User, data.user_id)
    if employee is None or not employee.is_active or data.branch_id not in {b.id for b in employee.branches}:
        raise HTTPException(status_code=404, detail="کارمند فعال این شعبه پیدا نشد.")
    row = db.scalar(select(EmployeeCompensation).where(
        EmployeeCompensation.user_id == data.user_id,
        EmployeeCompensation.branch_id == data.branch_id))
    if row is None:
        row = EmployeeCompensation(user_id=data.user_id, branch_id=data.branch_id,
            monthly_base_toman=data.monthly_base_toman,
            fixed_allowance_toman=data.fixed_allowance_toman,
            overtime_hourly_toman=data.overtime_hourly_toman,
            late_hourly_deduction_toman=data.late_hourly_deduction_toman,
            updated_by=user.id)
        db.add(row)
    else:
        row.monthly_base_toman = data.monthly_base_toman
        row.fixed_allowance_toman = data.fixed_allowance_toman
        row.overtime_hourly_toman = data.overtime_hourly_toman
        row.late_hourly_deduction_toman = data.late_hourly_deduction_toman
        row.updated_by = user.id
        row.updated_at = datetime.now(timezone.utc)
    db.add(AuditEvent(actor_user_id=user.id, action="payroll_compensation_updated",
                      target_user_id=data.user_id))
    db.commit()
    return {"user_id": row.user_id, "branch_id": row.branch_id,
        "monthly_base_toman": row.monthly_base_toman,
        "fixed_allowance_toman": row.fixed_allowance_toman,
        "overtime_hourly_toman": row.overtime_hourly_toman,
        "late_hourly_deduction_toman": row.late_hourly_deduction_toman}


@router.get("/payroll/compensation")
def get_compensation(branch_id: int = Query(ge=1, le=9),
                     user: User = Depends(current_user), db: Session = Depends(get_db)):
    _payroll_manager(user, branch_id, db)
    rows = db.execute(select(EmployeeCompensation, User.username).join(
        User, User.id == EmployeeCompensation.user_id).where(
        EmployeeCompensation.branch_id == branch_id).order_by(User.username)).all()
    return {"compensation": [{
        "user_id": row.user_id, "username": username, "branch_id": row.branch_id,
        "monthly_base_toman": row.monthly_base_toman,
        "fixed_allowance_toman": row.fixed_allowance_toman,
        "overtime_hourly_toman": row.overtime_hourly_toman,
        "late_hourly_deduction_toman": row.late_hourly_deduction_toman,
    } for row, username in rows]}


@router.post("/payroll/generate", status_code=201)
def generate_payroll(data: PayrollCreateInput, user: User = Depends(current_user),
                     db: Session = Depends(get_db)):
    _payroll_manager(user, data.branch_id, db)
    employee = db.get(User, data.user_id)
    if employee is None or not employee.is_active or data.branch_id not in {b.id for b in employee.branches}:
        raise HTTPException(status_code=404, detail="کارمند فعال این شعبه پیدا نشد.")
    existing = db.scalar(select(PayrollRecord).where(
        PayrollRecord.user_id == data.user_id, PayrollRecord.branch_id == data.branch_id,
        PayrollRecord.period == data.period))
    if existing:
        raise HTTPException(status_code=409, detail="فیش حقوقی این کارمند برای این ماه قبلاً ساخته شده است.")
    compensation = db.scalar(select(EmployeeCompensation).where(
        EmployeeCompensation.user_id == data.user_id,
        EmployeeCompensation.branch_id == data.branch_id))
    if compensation is None:
        raise HTTPException(status_code=409, detail="ابتدا حقوق پایه و نرخ‌های کارکرد این کارمند را تعریف کنید.")
    year, month = map(int, data.period.split("-"))
    start_date = date(year, month, 1)
    end_date = date(year + (month == 12), 1 if month == 12 else month + 1, 1) - timedelta(days=1)
    zone = ZoneInfo("Asia/Tehran")
    start_utc = datetime.combine(start_date, time.min, tzinfo=zone).astimezone(timezone.utc)
    end_utc = datetime.combine(end_date + timedelta(days=1), time.min, tzinfo=zone).astimezone(timezone.utc)
    shifts = db.scalars(select(ShiftAssignment).where(
        ShiftAssignment.user_id == data.user_id, ShiftAssignment.branch_id == data.branch_id,
        ShiftAssignment.shift_date >= start_date, ShiftAssignment.shift_date <= end_date)).all()
    events = db.scalars(select(AttendanceEvent).where(
        AttendanceEvent.user_id == data.user_id, AttendanceEvent.branch_id == data.branch_id,
        AttendanceEvent.created_at >= start_utc, AttendanceEvent.created_at < end_utc
    ).order_by(AttendanceEvent.created_at, AttendanceEvent.id)).all()
    events_by_day: dict[date, list[AttendanceEvent]] = {}
    for event in events:
        events_by_day.setdefault(event.created_at.astimezone(zone).date(), []).append(event)
    worked_minutes = 0
    scheduled_minutes = 0
    overtime_minutes = 0
    late_minutes = 0
    for shift in shifts:
        planned_start = datetime.combine(shift.shift_date, time.fromisoformat(shift.starts_at), tzinfo=zone)
        planned_end = datetime.combine(shift.shift_date, time.fromisoformat(shift.ends_at), tzinfo=zone)
        scheduled = max(0, int((planned_end - planned_start).total_seconds() // 60))
        scheduled_minutes += scheduled
        open_at = None
        first_in = None
        daily_worked = 0
        for event in events_by_day.get(shift.shift_date, []):
            stamp = event.created_at.astimezone(zone)
            if event.event_type == "check_in" and open_at is None:
                open_at = stamp
                if first_in is None:
                    first_in = stamp
            elif event.event_type == "check_out" and open_at is not None:
                daily_worked += max(0, int((stamp - open_at).total_seconds() // 60))
                open_at = None
        worked_minutes += daily_worked
        overtime_minutes += max(0, daily_worked - scheduled)
        if first_in:
            late_minutes += max(0, int((first_in - planned_start).total_seconds() // 60))
    overtime_pay = overtime_minutes * compensation.overtime_hourly_toman // 60
    late_deduction = late_minutes * compensation.late_hourly_deduction_toman // 60
    net = max(0, compensation.monthly_base_toman + compensation.fixed_allowance_toman +
              overtime_pay - late_deduction - data.manual_deduction_toman)
    row = PayrollRecord(user_id=data.user_id, branch_id=data.branch_id, period=data.period,
        monthly_base_toman=compensation.monthly_base_toman,
        fixed_allowance_toman=compensation.fixed_allowance_toman,
        overtime_minutes=overtime_minutes, overtime_pay_toman=overtime_pay,
        late_minutes=late_minutes, late_deduction_toman=late_deduction,
        manual_deduction_toman=data.manual_deduction_toman,
        worked_minutes=worked_minutes, scheduled_minutes=scheduled_minutes,
        net_payable_toman=net, note=data.note.strip(), created_by=user.id)
    db.add(row)
    db.add(AuditEvent(actor_user_id=user.id, action="payroll_generated", target_user_id=data.user_id))
    db.commit()
    db.refresh(row)
    return {"payroll": _payroll_dict(row, db)}


@router.get("/payroll/me")
def my_payroll(branch_id: int = Query(ge=1, le=9),
               user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_branch(user, branch_id, db)
    rows = db.scalars(select(PayrollRecord).where(
        PayrollRecord.user_id == user.id,
        PayrollRecord.branch_id == branch_id
    ).order_by(PayrollRecord.period.desc()).limit(24)).all()
    return {"payroll": [_payroll_dict(row, db) for row in rows]}


@router.get("/payroll")
def list_payroll(branch_id: int = Query(ge=1, le=9), period: str | None = None,
                 user: User = Depends(current_user), db: Session = Depends(get_db)):
    _payroll_manager(user, branch_id, db)
    query = select(PayrollRecord).where(PayrollRecord.branch_id == branch_id)
    if period:
        if not __import__("re").fullmatch(r"\\d{4}-(0[1-9]|1[0-2])", period):
            raise HTTPException(status_code=422, detail="ماه حقوق نامعتبر است.")
        query = query.where(PayrollRecord.period == period)
    rows = db.scalars(query.order_by(PayrollRecord.period.desc(), PayrollRecord.id.desc()).limit(300)).all()
    return {"payroll": [_payroll_dict(row, db) for row in rows]}


@router.post("/payroll/{payroll_id}/paid")
def mark_payroll_paid(payroll_id: int, data: PayrollPaymentInput,
                      user: User = Depends(current_user), db: Session = Depends(get_db)):
    row = db.get(PayrollRecord, payroll_id)
    if row is None:
        raise HTTPException(status_code=404, detail="فیش حقوقی پیدا نشد.")
    _payroll_manager(user, row.branch_id, db)
    if row.status == "paid":
        raise HTTPException(status_code=409, detail="این فیش قبلاً پرداخت شده است.")
    if row.net_payable_toman <= 0:
        raise HTTPException(status_code=422, detail="مبلغ خالص فیش باید بیشتر از صفر باشد.")
    from business import Expense, current_cash_on_hand, require_open_cash_session
    from accounting import post_source_journal
    if data.payment_method == "cash":
        require_open_cash_session(row.branch_id, db)
    if data.payment_method == "cash" and row.net_payable_toman > current_cash_on_hand(row.branch_id, db):
        raise HTTPException(status_code=409, detail="موجودی نقدی صندوق برای پرداخت کامل حقوق کافی نیست.")
    now = datetime.now(timezone.utc)
    expense = Expense(branch_id=row.branch_id, created_by=user.id,
        amount_toman=row.net_payable_toman, payment_method=data.payment_method,
        category="حقوق و دستمزد",
        description=f"پرداخت حقوق {employee.username if (employee := db.get(User, row.user_id)) else row.user_id} - {row.period}")
    db.add(expense)
    db.flush()
    payment_account = "1000" if data.payment_method == "cash" else "1010"
    try:
        post_source_journal(db, branch_id=row.branch_id,
            entry_date=now.astimezone(ZoneInfo("Asia/Tehran")).date(),
            description=f"ثبت خودکار پرداخت حقوق فیش #{row.id}",
            created_by=user.id, source_key=f"expense:{expense.id}",
            lines=[("5200", "هزینه حقوق و دستمزد", row.net_payable_toman, 0),
                   (payment_account, "پرداخت حقوق", 0, row.net_payable_toman)])
        row.status = "paid"
        row.payment_method = data.payment_method
        row.paid_by = user.id
        row.paid_at = now
        db.add(AuditEvent(actor_user_id=user.id, action="payroll_paid", target_user_id=row.user_id))
        db.commit()
    except Exception:
        db.rollback()
        raise
    return {"id": row.id, "status": row.status, "paid_at": row.paid_at.isoformat(),
            "expense_id": expense.id, "payment_method": data.payment_method,
            "amount_toman": row.net_payable_toman}


def _attendance_manager(user: User, branch_id: int, db: Session):
    require_branch(user, branch_id, db)
    if user.role not in {"owner", "branch_manager"}:
        raise HTTPException(status_code=403, detail="مدیریت شیفت و مرخصی برای نقش شما مجاز نیست.")


@router.get("/attendance/staff")
def attendance_staff(branch_id: int = Query(ge=1, le=9),
                     user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_branch(user, branch_id, db)
    if user.role not in {"owner", "branch_manager", "accountant"}:
        raise HTTPException(status_code=403, detail="فهرست کارکنان برای نقش شما مجاز نیست.")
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
        LeaveRequest.user_id == user.id,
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
    if row.user_id == user.id and user.role != "owner":
        raise HTTPException(status_code=403, detail="مدیر شعبه نمی‌تواند درخواست مرخصی خودش را تأیید کند.")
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
