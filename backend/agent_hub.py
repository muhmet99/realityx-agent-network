import re
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import Boolean, DateTime, String, Text, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from auth import Base, User, get_db, current_user, require_owner

class AgentRecord(Base):
    __tablename__ = "agent_registry"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(String(500))
    system_prompt: Mapped[str] = mapped_column(Text)
    model: Mapped[str | None] = mapped_column(String(120), nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

router = APIRouter(prefix="/v1/owner/agents", tags=["owner-agent-hub"])

class AgentInput(BaseModel):
    id: str = Field(min_length=2, max_length=64, pattern=r"^[a-z0-9][a-z0-9_-]*$")
    name: str = Field(min_length=2, max_length=120)
    description: str = Field(min_length=3, max_length=500)
    system_prompt: str = Field(min_length=10, max_length=12000)
    model: str | None = Field(default=None, max_length=120)
    enabled: bool = True

class AgentUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    description: str | None = Field(default=None, min_length=3, max_length=500)
    system_prompt: str | None = Field(default=None, min_length=10, max_length=12000)
    model: str | None = Field(default=None, max_length=120)
    enabled: bool | None = None

def serialize(agent: AgentRecord, include_prompt: bool = False):
    result = {"id": agent.id, "name": agent.name, "description": agent.description,
              "model": agent.model, "enabled": agent.enabled,
              "created_at": agent.created_at.isoformat() if agent.created_at else None}
    if include_prompt:
        result["system_prompt"] = agent.system_prompt
    return result

@router.get("")
def owner_list_agents(owner: User = Depends(require_owner), db: Session = Depends(get_db)):
    agents = db.scalars(select(AgentRecord).order_by(AgentRecord.created_at)).all()
    return {"agents": [serialize(a, include_prompt=True) for a in agents]}

@router.post("", status_code=201)
def add_agent(data: AgentInput, owner: User = Depends(require_owner), db: Session = Depends(get_db)):
    if db.get(AgentRecord, data.id):
        raise HTTPException(status_code=409, detail="شناسه این ایجنت قبلاً ثبت شده است.")
    agent = AgentRecord(**data.model_dump())
    db.add(agent)
    db.commit()
    db.refresh(agent)
    return serialize(agent)

@router.patch("/{agent_id}")
def edit_agent(agent_id: str, data: AgentUpdate, owner: User = Depends(require_owner), db: Session = Depends(get_db)):
    agent = db.get(AgentRecord, agent_id)
    if not agent:
        raise HTTPException(status_code=404, detail="ایجنت پیدا نشد.")
    for key, value in data.model_dump(exclude_unset=True).items():
        setattr(agent, key, value)
    db.commit()
    db.refresh(agent)
    return serialize(agent)

@router.delete("/{agent_id}")
def disable_agent(agent_id: str, owner: User = Depends(require_owner), db: Session = Depends(get_db)):
    agent = db.get(AgentRecord, agent_id)
    if not agent:
        raise HTTPException(status_code=404, detail="ایجنت پیدا نشد.")
    agent.enabled = False
    db.commit()
    return {"status": "disabled", "id": agent_id}

def seed_builtin_agents(db: Session):
    defaults = [
        ("general", "دستیار عمومی", "دستیار فارسی برای کارهای عمومی و هماهنگی درخواست‌ها.",
         "تو دستیار عمومی مهدیار هستی. دقیق، مفید و شفاف پاسخ بده. در صورت امکان فارسی پاسخ بده."),
        ("researcher", "پژوهشگر", "تحلیل، تحقیق و جمع‌بندی موضوعات.",
         "تو ایجنت پژوهشگر مهدیار هستی. ادعاهای نامطمئن را مشخص کن، واقعیت را از فرضیه جدا کن و منبع‌سازی نکن."),
        ("coder", "برنامه‌نویس", "کمک به طراحی، نوشتن و عیب‌یابی نرم‌افزار.",
         "تو ایجنت برنامه‌نویس مهدیار هستی. راه‌حل‌های دقیق، امن و قابل اجرا ارائه بده و محدودیت‌ها را صریح بگو."),
    ]
    for agent_id, name, description, prompt in defaults:
        if not db.get(AgentRecord, agent_id):
            db.add(AgentRecord(id=agent_id, name=name, description=description, system_prompt=prompt, enabled=True))
    db.commit()

def get_enabled_agent(db: Session, agent_id: str):
    agent = db.get(AgentRecord, agent_id)
    return agent if agent and agent.enabled else None

@router.get("/catalog/active")
def active_catalog(user: User = Depends(current_user), db: Session = Depends(get_db)):
    agents = db.scalars(select(AgentRecord).where(AgentRecord.enabled.is_(True)).order_by(AgentRecord.name)).all()
    return {"agents": [serialize(a) for a in agents]}
