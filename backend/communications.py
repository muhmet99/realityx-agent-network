import base64
import binascii
import hashlib
import json
import uuid
from datetime import datetime, timezone
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import DateTime, ForeignKey, Integer, LargeBinary, String, Text, UniqueConstraint, select, func
from sqlalchemy.orm import Mapped, Session, mapped_column
from sqlalchemy.exc import IntegrityError

from auth import Base, Branch, User, current_user, get_db
from business import require_branch, permitted_branch_ids

router = APIRouter(prefix="/v1", tags=["communications"])


class IdempotencyRecord(Base):
    """Durable request receipt committed atomically with the operation result."""
    __tablename__ = "idempotency_records"
    __table_args__ = (UniqueConstraint("user_id", "idempotency_key",
                                       name="uq_idempotency_user_key"),)
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    idempotency_key: Mapped[str] = mapped_column(String(36), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    route: Mapped[str] = mapped_column(String(120), nullable=False)
    response_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  default=lambda: datetime.now(timezone.utc))


def _idempotency_key(request: Request) -> str | None:
    raw = request.headers.get("Idempotency-Key", "").strip()
    if not raw:
        return None
    try:
        return str(uuid.UUID(raw))
    except (ValueError, AttributeError):
        raise HTTPException(status_code=400, detail="کلید تکرارپذیری درخواست معتبر نیست.")


def _message_request_hash(branch_id: int, subject: str, body: str) -> str:
    canonical = json.dumps(
        {"route": "/v1/internal/messages", "branch_id": branch_id,
         "subject": subject, "body": body},
        ensure_ascii=False, sort_keys=True, separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _replay_idempotent_message(db: Session, user: User, key: str,
                               request_hash: str) -> dict | None:
    record = db.scalar(select(IdempotencyRecord).where(
        IdempotencyRecord.user_id == user.id,
        IdempotencyRecord.idempotency_key == key,
    ))
    if record is None:
        return None
    if record.route != "/v1/internal/messages" or record.request_hash != request_hash:
        raise HTTPException(status_code=409,
                            detail="این کلید قبلاً برای محتوای دیگری استفاده شده است.")
    return json.loads(record.response_json)


class StaffMessage(Base):
    __tablename__ = "staff_messages"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    sender_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    subject: Mapped[str] = mapped_column(String(180))
    body: Mapped[str] = mapped_column(Text)
    reply: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(16), default="open")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    replied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

class StaffMessageAttachment(Base):
    __tablename__ = "staff_message_attachments"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    message_id: Mapped[int] = mapped_column(ForeignKey("staff_messages.id", ondelete="CASCADE"), index=True)
    filename: Mapped[str] = mapped_column(String(180))
    mime_type: Mapped[str] = mapped_column(String(80))
    size_bytes: Mapped[int] = mapped_column(Integer)
    content: Mapped[bytes] = mapped_column(LargeBinary)
    uploaded_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

class OwnerNotification(Base):
    __tablename__ = "owner_notifications"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    message_id: Mapped[int] = mapped_column(ForeignKey("staff_messages.id"), index=True)
    title: Mapped[str] = mapped_column(String(180))
    body: Mapped[str] = mapped_column(String(500))
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    sender_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    is_read: Mapped[bool] = mapped_column(default=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

class Announcement(Base):
    __tablename__ = "announcements"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    branch_id: Mapped[int | None] = mapped_column(ForeignKey("branches.id"), nullable=True, index=True)
    title: Mapped[str] = mapped_column(String(180))
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ManagerContact(Base):
    __tablename__ = "manager_contact"
    id: Mapped[int] = mapped_column(primary_key=True, default=1)
    phone_number: Mapped[str] = mapped_column(String(32), default="")
    updated_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class AnnouncementRecipient(Base):
    __tablename__ = "announcement_recipients"
    __table_args__ = (UniqueConstraint("announcement_id", "user_id", name="uq_announcement_recipient"),)
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    announcement_id: Mapped[int] = mapped_column(ForeignKey("announcements.id"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)


class AnnouncementAck(Base):
    __tablename__ = "announcement_acks"
    __table_args__ = (UniqueConstraint("announcement_id", "user_id", name="uq_announcement_user_ack"),)
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    announcement_id: Mapped[int] = mapped_column(ForeignKey("announcements.id"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    acknowledged_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class MessageInput(BaseModel):
    branch_id: int | None = Field(default=None, ge=1, le=9)
    subject: str = Field(min_length=2, max_length=180)
    body: str = Field(min_length=2, max_length=10000)


class MessageAttachmentInput(BaseModel):
    filename: str = Field(min_length=1, max_length=180)
    mime_type: str = Field(min_length=3, max_length=80)
    data_base64: str = Field(min_length=4, max_length=7_000_000)


class ManagerContactInput(BaseModel):
    phone_number: str = Field(min_length=8, max_length=20, pattern=r"^\+?[0-9]{8,15}$")


class DirectAnnouncementInput(BaseModel):
    user_id: str = Field(min_length=1, max_length=36)
    title: str = Field(min_length=2, max_length=180)
    body: str = Field(min_length=2, max_length=10000)


class ReplyInput(BaseModel):
    reply: str = Field(min_length=2, max_length=10000)


class AnnouncementInput(BaseModel):
    branch_id: int | None = Field(default=None, ge=1, le=9)
    title: str = Field(min_length=2, max_length=180)
    body: str = Field(min_length=2, max_length=10000)

class BulkAnnouncementInput(BaseModel):
    branch_ids: list[int] = Field(min_length=1, max_length=9)
    title: str = Field(min_length=2, max_length=180)
    body: str = Field(min_length=2, max_length=10000)


@router.get("/manager-contact")
def get_manager_contact(user: User = Depends(current_user), db: Session = Depends(get_db)):
    row = db.get(ManagerContact, 1)
    return {"phone_number": row.phone_number if row else ""}


@router.put("/manager-contact")
def set_manager_contact(data: ManagerContactInput, user: User = Depends(current_user),
                        db: Session = Depends(get_db)):
    if user.role != "owner":
        raise HTTPException(status_code=403, detail="تنظیم شماره مدیریت فقط برای مدیر اصلی مجاز است.")
    row = db.get(ManagerContact, 1)
    if row is None:
        row = ManagerContact(id=1, phone_number=data.phone_number, updated_by=user.id)
        db.add(row)
    else:
        row.phone_number = data.phone_number
        row.updated_by = user.id
        row.updated_at = datetime.now(timezone.utc)
    db.commit()
    return {"phone_number": row.phone_number, "status": "saved"}


@router.post("/internal/messages", status_code=201)
def send_message(data: MessageInput, request: Request,
                 user: User = Depends(current_user), db: Session = Depends(get_db)):
    assigned = [branch.id for branch in user.branches]
    branch_id = data.branch_id
    if branch_id is None:
        if len(assigned) != 1:
            raise HTTPException(status_code=422, detail="شعبه پیام را انتخاب کنید.")
        branch_id = assigned[0]
    require_branch(user, branch_id, db)
    subject, body = data.subject.strip(), data.body.strip()
    key = _idempotency_key(request)
    request_hash = _message_request_hash(branch_id, subject, body)
    if key:
        replay = _replay_idempotent_message(db, user, key, request_hash)
        if replay is not None:
            return replay

    row = StaffMessage(sender_id=user.id, branch_id=branch_id,
                       subject=subject, body=body)
    db.add(row)
    db.flush()
    owners = db.scalars(select(User).where(User.role == "owner", User.is_active.is_(True))).all()
    for owner in owners:
        db.add(OwnerNotification(owner_id=owner.id, message_id=row.id, branch_id=row.branch_id,
                                 sender_id=user.id, title=f"پیام جدید از {user.username}",
                                 body=row.subject))
    result = {"id": row.id, "status": row.status, "created_at": row.created_at.isoformat(),
              "owner_notifications_created": len(owners)}
    if key:
        db.add(IdempotencyRecord(
            user_id=user.id, idempotency_key=key, request_hash=request_hash,
            route="/v1/internal/messages",
            response_json=json.dumps(result, ensure_ascii=False, separators=(",", ":")),
        ))
    try:
        # The message, owner notifications and replay receipt share one commit.
        db.commit()
    except IntegrityError:
        db.rollback()
        if key:
            replay = _replay_idempotent_message(db, user, key, request_hash)
            if replay is not None:
                return replay
        raise HTTPException(status_code=409,
                            detail="درخواست هم‌زمان ثبت شد؛ وضعیت را تازه‌سازی و دوباره بررسی کنید.")
    return result


@router.get("/internal/messages")
def list_messages(limit: int = Query(default=50, ge=1, le=200),
                  user: User = Depends(current_user), db: Session = Depends(get_db)):
    query = select(StaffMessage).order_by(StaffMessage.created_at.desc()).limit(limit)
    if user.role != "owner":
        query = query.where(StaffMessage.sender_id == user.id)
    rows = db.scalars(query).all()
    result = []
    for row in rows:
        branch = db.get(Branch, row.branch_id)
        sender = db.get(User, row.sender_id)
        result.append({"id": row.id, "branch_id": row.branch_id,
                       "branch_name": branch.name if branch else f"شعبه {row.branch_id}",
                       "sender_username": sender.username if sender else "",
                       "subject": row.subject, "body": row.body, "reply": row.reply,
                       "status": row.status, "created_at": row.created_at.isoformat(),
                       "replied_at": row.replied_at.isoformat() if row.replied_at else None})
    return {"messages": result}


def _message_attachment_access(message: StaffMessage, user: User, db: Session):
    if user.role == "owner":
        return
    require_branch(user, message.branch_id, db)
    if message.sender_id != user.id:
        raise HTTPException(status_code=403, detail="دسترسی به پیوست این پیام مجاز نیست.")


@router.post("/internal/messages/{message_id}/attachments", status_code=201)
def upload_message_attachment(message_id: int, data: MessageAttachmentInput,
                              user: User = Depends(current_user), db: Session = Depends(get_db)):
    message = db.get(StaffMessage, message_id)
    if message is None:
        raise HTTPException(status_code=404, detail="پیام پیدا نشد.")
    _message_attachment_access(message, user, db)
    allowed_types = {"application/pdf", "image/jpeg", "image/png", "text/plain"}
    if data.mime_type.lower() not in allowed_types:
        raise HTTPException(status_code=415, detail="فقط PDF، تصویر JPG/PNG و فایل متنی مجاز است.")
    filename = data.filename.replace("\\", "/").split("/")[-1].strip()
    if not filename or filename in {".", ".."}:
        raise HTTPException(status_code=422, detail="نام فایل معتبر نیست.")
    try:
        content = base64.b64decode(data.data_base64, validate=True)
    except (binascii.Error, ValueError):
        raise HTTPException(status_code=422, detail="محتوای فایل معتبر نیست.")
    if not content or len(content) > 5 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="حجم فایل باید بین ۱ بایت تا ۵ مگابایت باشد.")
    valid_signature = (
        (data.mime_type == "application/pdf" and content.startswith(b"%PDF-")) or
        (data.mime_type == "image/jpeg" and content.startswith(b"\\xff\\xd8\\xff")) or
        (data.mime_type == "image/png" and content.startswith(b"\\x89PNG\\r\\n\\x1a\\n")) or
        (data.mime_type == "text/plain" and b"\\x00" not in content)
    )
    if not valid_signature:
        raise HTTPException(status_code=415, detail="محتوای فایل با نوع اعلام‌شده سازگار نیست.")
    current_count = db.scalar(select(func.count(StaffMessageAttachment.id)).where(
        StaffMessageAttachment.message_id == message.id)) or 0
    current_size = db.scalar(select(func.coalesce(func.sum(StaffMessageAttachment.size_bytes), 0)).where(
        StaffMessageAttachment.message_id == message.id)) or 0
    if current_count >= 10 or current_size + len(content) > 20 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="هر پیام حداکثر ۱۰ پیوست و مجموعاً ۲۰ مگابایت می‌تواند داشته باشد.")
    row = StaffMessageAttachment(message_id=message.id, filename=filename,
        mime_type=data.mime_type.lower(), size_bytes=len(content),
        content=content, uploaded_by=user.id)
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"id": row.id, "message_id": row.message_id, "filename": row.filename,
        "mime_type": row.mime_type, "size_bytes": row.size_bytes,
        "created_at": row.created_at.isoformat()}


@router.get("/internal/messages/{message_id}/attachments")
def list_message_attachments(message_id: int, user: User = Depends(current_user),
                             db: Session = Depends(get_db)):
    message = db.get(StaffMessage, message_id)
    if message is None:
        raise HTTPException(status_code=404, detail="پیام پیدا نشد.")
    _message_attachment_access(message, user, db)
    rows = db.scalars(select(StaffMessageAttachment).where(
        StaffMessageAttachment.message_id == message_id).order_by(
        StaffMessageAttachment.created_at, StaffMessageAttachment.id)).all()
    return {"attachments": [{"id": row.id, "filename": row.filename,
        "mime_type": row.mime_type, "size_bytes": row.size_bytes,
        "created_at": row.created_at.isoformat()} for row in rows]}


@router.get("/internal/messages/{message_id}/attachments/{attachment_id}")
def download_message_attachment(message_id: int, attachment_id: int,
                                user: User = Depends(current_user), db: Session = Depends(get_db)):
    message = db.get(StaffMessage, message_id)
    if message is None:
        raise HTTPException(status_code=404, detail="پیام پیدا نشد.")
    _message_attachment_access(message, user, db)
    row = db.scalar(select(StaffMessageAttachment).where(
        StaffMessageAttachment.id == attachment_id,
        StaffMessageAttachment.message_id == message_id))
    if row is None:
        raise HTTPException(status_code=404, detail="پیوست پیدا نشد.")
    return Response(content=row.content, media_type=row.mime_type, headers={
        "Content-Length": str(row.size_bytes),
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(row.filename)}",
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, no-store",
    })


@router.post("/internal/messages/{message_id}/reply")
def reply_message(message_id: int, data: ReplyInput,
                  user: User = Depends(current_user), db: Session = Depends(get_db)):
    if user.role != "owner":
        raise HTTPException(status_code=403, detail="پاسخ به پیام کارکنان فقط برای مالک مجاز است.")
    row = db.get(StaffMessage, message_id)
    if row is None:
        raise HTTPException(status_code=404, detail="پیام پیدا نشد.")
    row.reply = data.reply.strip()
    row.status = "answered"
    row.replied_at = datetime.now(timezone.utc)
    db.commit()
    return {"id": row.id, "status": row.status}

@router.get("/notifications")
def list_notifications(limit: int = Query(default=50, ge=1, le=200),
                       user: User = Depends(current_user), db: Session = Depends(get_db)):
    if user.role != "owner":
        raise HTTPException(status_code=403, detail="این صندوق اعلان فقط برای مدیر کل است.")
    rows = db.scalars(select(OwnerNotification).where(
        OwnerNotification.owner_id == user.id).order_by(
        OwnerNotification.created_at.desc()).limit(limit)).all()
    unread_count = db.scalar(select(func.count(OwnerNotification.id)).where(
        OwnerNotification.owner_id == user.id, OwnerNotification.is_read.is_(False))) or 0
    return {"unread_count": unread_count, "notifications": [
        {"id": row.id, "message_id": row.message_id, "branch_id": row.branch_id,
         "sender_id": row.sender_id, "title": row.title, "body": row.body,
         "is_read": row.is_read, "created_at": row.created_at.isoformat()}
        for row in rows]}

@router.post("/notifications/{notification_id}/read")
def mark_notification_read(notification_id: int, user: User = Depends(current_user),
                           db: Session = Depends(get_db)):
    if user.role != "owner":
        raise HTTPException(status_code=403, detail="این صندوق اعلان فقط برای مدیر کل است.")
    row = db.scalar(select(OwnerNotification).where(
        OwnerNotification.id == notification_id, OwnerNotification.owner_id == user.id))
    if row is None:
        raise HTTPException(status_code=404, detail="اعلان پیدا نشد.")
    if not row.is_read:
        row.is_read = True
        row.read_at = datetime.now(timezone.utc)
        db.commit()
    return {"id": row.id, "is_read": True}

@router.post("/announcements", status_code=201)
def create_announcement(data: AnnouncementInput,
                        user: User = Depends(current_user), db: Session = Depends(get_db)):
    if user.role != "owner":
        raise HTTPException(status_code=403, detail="صدور ابلاغیه فقط برای مالک مجاز است.")
    if data.branch_id is not None:
        require_branch(user, data.branch_id, db)
    row = Announcement(created_by=user.id, branch_id=data.branch_id,
                        title=data.title.strip(), body=data.body.strip())
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"id": row.id, "branch_id": row.branch_id, "created_at": row.created_at.isoformat()}


@router.post("/announcements/bulk", status_code=201)
def create_bulk_announcement(data: BulkAnnouncementInput,
                             user: User = Depends(current_user), db: Session = Depends(get_db)):
    if user.role != "owner":
        raise HTTPException(status_code=403, detail="صدور ابلاغیه فقط برای مالک مجاز است.")
    branch_ids = data.branch_ids
    if len(set(branch_ids)) != len(branch_ids) or any(branch_id < 1 or branch_id > 9 for branch_id in branch_ids):
        raise HTTPException(status_code=422, detail="فهرست شعب باید شامل شماره‌های یکتا از ۱ تا ۹ باشد.")
    branches = db.scalars(select(Branch).where(Branch.id.in_(branch_ids))).all()
    if {branch.id for branch in branches} != set(branch_ids):
        raise HTTPException(status_code=422, detail="یکی از شعب انتخاب‌شده وجود ندارد.")
    rows = [
        Announcement(created_by=user.id, branch_id=branch_id,
                     title=data.title.strip(), body=data.body.strip())
        for branch_id in branch_ids
    ]
    try:
        db.add_all(rows)
        db.flush()
        created = [{"id": row.id, "branch_id": row.branch_id} for row in rows]
        db.commit()
    except Exception:
        db.rollback()
        raise
    return {"created_count": len(created), "announcements": created}


@router.post("/announcements/direct", status_code=201)
def create_direct_announcement(data: DirectAnnouncementInput,
                               user: User = Depends(current_user), db: Session = Depends(get_db)):
    if user.role != "owner":
        raise HTTPException(status_code=403, detail="ارسال پیام مستقیم فقط برای مدیر اصلی مجاز است.")
    recipient = db.get(User, data.user_id)
    if recipient is None or not recipient.is_active or recipient.role == "owner":
        raise HTTPException(status_code=404, detail="کارمند فعال پیدا نشد.")
    row = Announcement(created_by=user.id, branch_id=None,
                       title=data.title.strip(), body=data.body.strip())
    try:
        db.add(row)
        db.flush()
        db.add(AnnouncementRecipient(announcement_id=row.id, user_id=recipient.id))
        db.commit()
    except Exception:
        db.rollback()
        raise
    return {"id": row.id, "recipient_user_id": recipient.id, "created_at": row.created_at.isoformat()}


@router.get("/announcements")
def list_announcements(user: User = Depends(current_user), db: Session = Depends(get_db)):
    allowed = permitted_branch_ids(user)
    rows = db.scalars(select(Announcement).order_by(Announcement.created_at.desc())).all()
    result = []
    for row in rows:
        recipients = db.scalars(select(AnnouncementRecipient.user_id).where(
            AnnouncementRecipient.announcement_id == row.id)).all()
        if user.role != "owner":
            if recipients:
                if user.id not in recipients:
                    continue
            elif row.branch_id is not None and allowed is not None and row.branch_id not in allowed:
                continue
        ack = db.scalar(select(AnnouncementAck).where(
            AnnouncementAck.announcement_id == row.id, AnnouncementAck.user_id == user.id))
        branch = db.get(Branch, row.branch_id) if row.branch_id is not None else None
        result.append({"id": row.id, "branch_id": row.branch_id,
                       "branch_name": branch.name if branch else ("پیام مستقیم" if recipients else "همه شعب"),
                       "title": row.title, "body": row.body, "created_at": row.created_at.isoformat(),
                       "direct": bool(recipients), "acknowledged": ack is not None})
    return {"announcements": result}


@router.post("/announcements/{announcement_id}/ack")
def acknowledge_announcement(announcement_id: int,
                             user: User = Depends(current_user), db: Session = Depends(get_db)):
    row = db.get(Announcement, announcement_id)
    if row is None:
        raise HTTPException(status_code=404, detail="ابلاغیه پیدا نشد.")
    recipients = db.scalars(select(AnnouncementRecipient.user_id).where(
        AnnouncementRecipient.announcement_id == row.id)).all()
    if recipients and user.id not in recipients:
        raise HTTPException(status_code=403, detail="این پیام مستقیم برای حساب شما ارسال نشده است.")
    if row.branch_id is not None:
        require_branch(user, row.branch_id, db)
    existing = db.scalar(select(AnnouncementAck).where(
        AnnouncementAck.announcement_id == row.id, AnnouncementAck.user_id == user.id))
    if existing is None:
        db.add(AnnouncementAck(announcement_id=row.id, user_id=user.id))
        db.commit()
    return {"id": row.id, "acknowledged": True}


@router.get("/announcements/{announcement_id}/status")
def announcement_delivery_status(announcement_id: int,
                                 user: User = Depends(current_user),
                                 db: Session = Depends(get_db)):
    """Owner-only delivery and acknowledgement audit for an announcement."""
    if user.role != "owner":
        raise HTTPException(status_code=403, detail="گزارش دریافت و تأیید ابلاغیه فقط برای مدیر اصلی مجاز است.")
    announcement = db.get(Announcement, announcement_id)
    if announcement is None:
        raise HTTPException(status_code=404, detail="ابلاغیه پیدا نشد.")

    direct_recipients = db.scalars(select(AnnouncementRecipient.user_id).where(
        AnnouncementRecipient.announcement_id == announcement.id)).all()
    if direct_recipients:
        recipients = db.scalars(select(User).where(
            User.id.in_(direct_recipients), User.is_active.is_(True)).order_by(User.username)).all()
    else:
        recipients = db.scalars(select(User).where(User.is_active.is_(True),
            User.role != "owner").order_by(User.username)).all()
        if announcement.branch_id is not None:
            recipients = [recipient for recipient in recipients
                          if any(branch.id == announcement.branch_id for branch in recipient.branches)]

    ack_rows = db.scalars(select(AnnouncementAck).where(
        AnnouncementAck.announcement_id == announcement.id)).all()
    acknowledgements = {row.user_id: row.acknowledged_at for row in ack_rows}
    deliveries = []
    for recipient in recipients:
        branch_names = [branch.name for branch in recipient.branches]
        deliveries.append({
            "user_id": recipient.id,
            "username": recipient.username,
            "role": recipient.role,
            "branch_names": branch_names,
            "acknowledged": recipient.id in acknowledgements,
            "acknowledged_at": acknowledgements[recipient.id].isoformat()
                if recipient.id in acknowledgements else None,
        })
    acknowledged_count = sum(1 for item in deliveries if item["acknowledged"])
    return {
        "announcement_id": announcement.id,
        "title": announcement.title,
        "recipient_count": len(deliveries),
        "acknowledged_count": acknowledged_count,
        "pending_count": len(deliveries) - acknowledged_count,
        "deliveries": deliveries,
    }
