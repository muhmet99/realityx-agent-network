import os
import uuid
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

def create_access_token(user: User) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user.id, "role": user.role,
        "iat": now, "exp": now + timedelta(minutes=ACCESS_TOKEN_MINUTES),
        "jti": str(uuid.uuid4()),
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
def login(data: LoginInput, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.username == data.username))
    # Always perform an Argon2 verification to reduce username enumeration timing differences.
    candidate_hash = user.password_hash if user else DUMMY_PASSWORD_HASH
    password_ok = verify_password(data.password, candidate_hash)
    if not user or not password_ok:
        raise HTTPException(status_code=401, detail="نام کاربری یا رمز عبور اشتباه است.")
    if not user.is_active:
        raise HTTPException(status_code=403, detail="این حساب غیرفعال است.")
    db.add(AuditEvent(actor_user_id=user.id, action="login_success"))
    db.commit()
    return {
        "access_token": create_access_token(user), "token_type": "bearer",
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
    db.add(AuditEvent(actor_user_id=user.id, action="password_changed"))
    db.commit()
    return {"status": "ok", "message": "رمز عبور تغییر کرد. برای ادامه دوباره وارد شوید."}

@router.post("/users", status_code=201)
def create_user(data: CreateUserInput, owner: User = Depends(require_owner), db: Session = Depends(get_db)):
    if db.scalar(select(User).where(User.username == data.username)):
        raise HTTPException(status_code=409, detail="این نام کاربری قبلاً استفاده شده است.")
    branches = list(db.scalars(select(Branch).where(Branch.id.in_(data.branch_ids))).all()) if data.branch_ids else []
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
    db.add(AuditEvent(actor_user_id=owner.id, action="user_deactivated", target_user_id=user.id))
    db.commit()
    return {"status": "ok"}

def initialize_auth():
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
