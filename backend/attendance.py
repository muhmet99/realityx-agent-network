from datetime import datetime, timezone
from math import asin, cos, radians, sin, sqrt
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, UniqueConstraint, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from auth import Base, User, current_user, get_db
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
