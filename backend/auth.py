import os
import uuid
import hashlib
from datetime import datetime, timedelta, timezone
from typing import Generator

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from jose import JWTError, jwt
from passlib.context import CryptContext
from pydantic import BaseModel, Field
from sqlalchemy import Boolean, DateTime, ForeignKey, String, Table, Column, create_engine, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship, sessionmaker

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./mahdyar.db")
JWT_SECRET = os.getenv("JWT_SECRET", "")
if not JWT_SECRET:
    if os.getenv("APP_ENV", "development").lower() == "production":
        raise RuntimeError("JWT_SECRET must be configured in production")
    JWT_SECRET = "development-only-change-this-secret-before-deployment"
JWT_ALGORITHM = "HS256"
ACCESS_TOKEN_MINUTES = int(os.getenv("ACCESS_TOKEN_MINUTES", "15"))
pwd_context = CryptContext(schemes=["argon2"], deprecated="auto")
# Used to perform a password hash verification even when a username is unknown.
DUMMY_PASSWORD_HASH = pwd_context.hash("mahdyar-dummy-password-never-valid")

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {},
    pool_pre_ping=True,
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

class Base(DeclarativeBase):
    pass

user_branches = Table(
    "user_branches", Base.metadata,
    Column("user_id", ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    Column("branch_id", ForeignKey("branches.id", ondelete="CASCADE"), primary_key=True),
)

class Branch(Base):
    __tablename__ = "branches"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    users: Mapped[list["User"]] = relationship(secondary=user_branches, back_populates="branches")

class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(32), default="staff")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    branches: Mapped[list[Branch]] = relationship(secondary=user_branches, back_populates="users")

class AuthSession(Base):
    __tablename__ = "auth_sessions"
    jti: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

class LoginThrottle(Base):
    __tablename__ = "login_throttles"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    failed_attempts: Mapped[int] = mapped_column(default=0)
    window_started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class AuditEvent(Base):
    __tablename__ = "audit_events"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    actor_user_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    action: Mapped[str] = mapped_column(String(80))
    target_user_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

def hash_password(password: str) -> str:
    return pwd_context.hash(password)

def verify_password(password: str, password_hash: str) -> bool:
    return pwd_context.verify(password, password_hash)

def create_access_token(user: User, db: Session) -> str:
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(minutes=ACCESS_TOKEN_MINUTES)
    jti = str(uuid.uuid4())
    db.add(AuthSession(jti=jti, user_id=user.id, expires_at=expires_at))
    db.flush()
    payload = {
        "sub": user.id, "role": user.role,
        "iat": now, "exp": expires_at,
        "jti": jti,
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)

def current_user(
    request: Request,
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> User:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="ابتدا وارد حساب شوید.")
    token = authorization[7:].strip()
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        user_id = payload.get("sub")
    except JWTError:
        raise HTTPException(status_code=401, detail="نشست معتبر نیست یا منقضی شده است.")
    user = db.get(User, user_id) if user_id else None
    if not user or not user.is_active:
        raise HTTPException(status_code=401, detail="حساب فعال نیست.")
    session_id = payload.get("jti")
    session = db.get(AuthSession, session_id) if session_id else None
    now = datetime.now(timezone.utc)
    if not session or session.user_id != user.id or session.revoked_at is not None:
        raise HTTPException(status_code=401, detail="این نشست لغو شده است؛ دوباره وارد شوید.")
    expires_at = session.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if expires_at <= now:
        raise HTTPException(status_code=401, detail="نشست منقضی شده است؛ دوباره وارد شوید.")
    # A first-login account may access only /me and change-password until its
    # temporary password has been replaced. Enforce this in the API, not UI.
    if user.must_change_password and request.url.path not in {
        "/v1/auth/me", "/v1/auth/change-password"
    }:
        raise HTTPException(status_code=403, detail="برای ادامه ابتدا رمز اولیه را تغییر دهید.")
    return user

def require_owner(user: User = Depends(current_user)) -> User:
    if user.role != "owner":
        raise HTTPException(status_code=403, detail="این عملیات فقط برای مالک سامانه مجاز است.")
    return user

class LoginInput(BaseModel):
    username: str = Field(min_length=3, max_length=64)
    password: str = Field(min_length=1, max_length=256)

class CreateUserInput(BaseModel):
    username: str = Field(min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9._-]+$")
    password: str = Field(min_length=12, max_length=256)
    role: str = Field(pattern=r"^(branch_manager|accountant|warehouse|staff|technician)$")
    branch_ids: list[int] = Field(default_factory=list, max_length=9)

class ChangePasswordInput(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=12, max_length=256)

router = APIRouter(prefix="/v1/auth", tags=["authentication"])

@router.post("/login")
def login(data: LoginInput, request: Request, db: Session = Depends(get_db)):
    # A persistent per-account-and-client throttle survives API restarts. Only a
    # one-way digest is stored; raw usernames and client addresses are not kept.
    client_host = request.client.host if request.client else "unknown"
    throttle_key = hashlib.sha256(
        f"{data.username.strip().casefold()}|{client_host}".encode("utf-8")
    ).hexdigest()
    now = datetime.now(timezone.utc)
    throttle = db.get(LoginThrottle, throttle_key)
    if throttle and throttle.locked_until:
        locked_until = throttle.locked_until
        if locked_until.tzinfo is None:
            locked_until = locked_until.replace(tzinfo=timezone.utc)
        if locked_until > now:
            raise HTTPException(status_code=429, detail="به‌دلیل تلاش‌های ناموفق، ورود موقتاً قفل شده است. بعداً دوباره تلاش کنید.")
    user = db.scalar(select(User).where(User.username == data.username.strip()))
    # Always perform an Argon2 verification to reduce username enumeration timing differences.
    candidate_hash = user.password_hash if user else DUMMY_PASSWORD_HASH
    password_ok = verify_password(data.password, candidate_hash)
    if not user or not password_ok or not user.is_active:
        if throttle is None:
            throttle = LoginThrottle(key=throttle_key, failed_attempts=0,
                                     window_started_at=now, updated_at=now)
            db.add(throttle)
        window_started = throttle.window_started_at
        if window_started.tzinfo is None:
            window_started = window_started.replace(tzinfo=timezone.utc)
        if now - window_started > timedelta(minutes=15):
            throttle.failed_attempts = 0
            throttle.window_started_at = now
            throttle.locked_until = None
        throttle.failed_attempts += 1
        throttle.updated_at = now
        if throttle.failed_attempts >= 5:
            throttle.locked_until = now + timedelta(minutes=15)
        db.add(AuditEvent(actor_user_id=None, action="login_failed",
                          target_user_id=user.id if user else None))
        db.commit()
        if not user or not password_ok:
            if throttle.failed_attempts >= 5:
                raise HTTPException(status_code=429, detail="به‌دلیل تلاش‌های ناموفق، ورود موقتاً قفل شده است. ۱۵ دقیقه بعد دوباره تلاش کنید.")
            raise HTTPException(status_code=401, detail="نام کاربری یا رمز عبور اشتباه است.")
        raise HTTPException(status_code=403, detail="این حساب غیرفعال است.")
    if throttle:
        db.delete(throttle)
    access_token = create_access_token(user, db)
    db.add(AuditEvent(actor_user_id=user.id, action="login_success"))
    db.commit()
    return {
        "access_token": access_token, "token_type": "bearer",
        "expires_in": ACCESS_TOKEN_MINUTES * 60,
        "must_change_password": user.must_change_password,
        "user": {"id": user.id, "username": user.username, "role": user.role,
                 "branch_ids": [b.id for b in user.branches]},
    }

@router.get("/me")
def me(user: User = Depends(current_user)):
    return {"id": user.id, "username": user.username, "role": user.role,
            "branch_ids": [b.id for b in user.branches],
            "must_change_password": user.must_change_password}

@router.post("/change-password")
def change_password(data: ChangePasswordInput, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if not verify_password(data.current_password, user.password_hash):
        raise HTTPException(status_code=400, detail="رمز فعلی صحیح نیست.")
    user.password_hash = hash_password(data.new_password)
    user.must_change_password = False
    db.query(AuthSession).filter(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None)).update(
        {AuthSession.revoked_at: datetime.now(timezone.utc)}, synchronize_session=False
    )
    db.add(AuditEvent(actor_user_id=user.id, action="password_changed"))
    db.commit()
    return {"status": "ok", "message": "رمز عبور تغییر کرد. برای ادامه دوباره وارد شوید."}

@router.post("/users", status_code=201)
def create_user(data: CreateUserInput, owner: User = Depends(require_owner), db: Session = Depends(get_db)):
    if db.scalar(select(User).where(User.username == data.username)):
        raise HTTPException(status_code=409, detail="این نام کاربری قبلاً استفاده شده است.")
    if not data.branch_ids:
        raise HTTPException(status_code=400, detail="برای هر حساب کارمندی باید حداقل یک شعبه تعیین شود.")
    branches = list(db.scalars(select(Branch).where(Branch.id.in_(data.branch_ids))).all())
    if len(branches) != len(set(data.branch_ids)):
        raise HTTPException(status_code=400, detail="شناسه یکی از شعب معتبر نیست.")
    user = User(username=data.username, password_hash=hash_password(data.password),
                role=data.role, must_change_password=True, branches=branches)
    db.add(user)
    db.flush()
    db.add(AuditEvent(actor_user_id=owner.id, action="user_created", target_user_id=user.id))
    db.commit()
    return {"id": user.id, "username": user.username, "role": user.role,
            "branch_ids": [b.id for b in user.branches], "must_change_password": True}

@router.patch("/users/{user_id}/deactivate")
def deactivate_user(user_id: str, owner: User = Depends(require_owner), db: Session = Depends(get_db)):
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="حساب پیدا نشد.")
    if user.role == "owner":
        raise HTTPException(status_code=400, detail="غیرفعال‌سازی حساب مالک از این مسیر مجاز نیست.")
    user.is_active = False
    db.query(AuthSession).filter(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None)).update(
        {AuthSession.revoked_at: datetime.now(timezone.utc)}, synchronize_session=False
    )
    db.add(AuditEvent(actor_user_id=owner.id, action="user_deactivated", target_user_id=user.id))
    db.commit()
    return {"status": "ok"}

class UserUpdateInput(BaseModel):
    role: str | None = Field(default=None, pattern=r"^(branch_manager|accountant|warehouse|staff|technician)$")
    branch_ids: list[int] | None = Field(default=None, max_length=9)
    is_active: bool | None = None

class ResetPasswordInput(BaseModel):
    new_password: str = Field(min_length=12, max_length=256)

@router.get("/users")
def list_users(owner: User = Depends(require_owner), db: Session = Depends(get_db)):
    users = db.scalars(select(User).order_by(User.created_at.desc())).all()
    return {"users": [
        {"id": u.id, "username": u.username, "role": u.role,
         "is_active": u.is_active, "must_change_password": u.must_change_password,
         "branch_ids": [b.id for b in u.branches],
         "created_at": u.created_at.isoformat() if u.created_at else None}
        for u in users
    ]}

@router.patch("/users/{user_id}")
def update_user(user_id: str, data: UserUpdateInput, owner: User = Depends(require_owner),
                db: Session = Depends(get_db)):
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="حساب پیدا نشد.")
    if user.role == "owner":
        raise HTTPException(status_code=400, detail="تغییر حساب مالک از این مسیر مجاز نیست.")
    changes = data.model_dump(exclude_unset=True, exclude_none=True)
    if "branch_ids" in changes:
        ids = changes.pop("branch_ids")
        if not ids:
            raise HTTPException(status_code=400, detail="برای هر حساب کارمندی باید حداقل یک شعبه تعیین شود.")
        branches = list(db.scalars(select(Branch).where(Branch.id.in_(ids))).all())
        if len(branches) != len(set(ids)):
            raise HTTPException(status_code=400, detail="شناسه یکی از شعب معتبر نیست.")
        user.branches = branches
    for key, value in changes.items():
        setattr(user, key, value)
    if changes.get("is_active") is False:
        db.query(AuthSession).filter(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None)).update(
            {AuthSession.revoked_at: datetime.now(timezone.utc)}, synchronize_session=False
        )
    db.add(AuditEvent(actor_user_id=owner.id, action="user_updated", target_user_id=user.id))
    db.commit()
    return {"status": "ok", "id": user.id, "role": user.role,
            "is_active": user.is_active, "branch_ids": [b.id for b in user.branches]}

@router.post("/users/{user_id}/reset-password")
def reset_user_password(user_id: str, data: ResetPasswordInput, owner: User = Depends(require_owner),
                        db: Session = Depends(get_db)):
    user = db.get(User, user_id)
    if not user or user.role == "owner":
        raise HTTPException(status_code=404, detail="حساب قابل بازنشانی پیدا نشد.")
    user.password_hash = hash_password(data.new_password)
    user.must_change_password = True
    db.query(AuthSession).filter(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None)).update(
        {AuthSession.revoked_at: datetime.now(timezone.utc)}, synchronize_session=False
    )
    db.add(AuditEvent(actor_user_id=owner.id, action="user_password_reset", target_user_id=user.id))
    db.commit()
    return {"status": "ok", "must_change_password": True}

@router.post("/logout")
def logout(request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    authorization = request.headers.get("authorization", "")
    token = authorization[7:].strip()
    payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
    session = db.get(AuthSession, payload.get("jti"))
    if session and session.revoked_at is None:
        session.revoked_at = datetime.now(timezone.utc)
        db.add(AuditEvent(actor_user_id=user.id, action="logout"))
        db.commit()
    return {"status": "ok"}

def initialize_auth():
    # Development can bootstrap tables automatically. Production must apply
    # versioned Alembic migrations before the API process starts.
    auto_create = os.getenv("SCHEMA_AUTO_CREATE", "true" if os.getenv("APP_ENV", "development").lower() != "production" else "false")
    if auto_create.strip().lower() in {"1", "true", "yes"}:
        Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        for index in range(1, 10):
            branch_name = f"شعبه {index}"
            if not db.scalar(select(Branch).where(Branch.name == branch_name)):
                db.add(Branch(name=branch_name))
        db.commit()
    owner_username = os.getenv("OWNER_USERNAME", "").strip()
    owner_password = os.getenv("OWNER_PASSWORD", "")
    if owner_username and owner_password:
        if len(owner_password) < 16:
            raise RuntimeError("OWNER_PASSWORD must contain at least 16 characters")
        with SessionLocal() as db:
            existing = db.scalar(select(User).where(User.role == "owner"))
            if not existing:
                db.add(User(username=owner_username, password_hash=hash_password(owner_password),
                            role="owner", is_active=True, must_change_password=True))
                db.commit()
