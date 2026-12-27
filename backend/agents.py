"""Extensible agent registry with fail-closed administrative mutations.

Registry records describe agents and their declared permissions. They do not
grant execution capability; no tool executor is implemented by this module.
"""
import hmac
import json
import os
import re
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator

DATA_DIR = Path(os.getenv("REALITYX_DATA_DIR", str(Path(__file__).resolve().parent.parent / "data")))
DATA_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA_DIR / "realityx.sqlite3"
router = APIRouter(prefix="/v1/agents", tags=["agent-registry"])

# These are capability identifiers, not implemented tools. An allowlist entry
# remains inert until a separately reviewed executor supports it.
ALLOWED_TOOL_IDS = {
    "llm.generate",
    "memory.read",
    "memory.write",
    "http.request",
    "n8n.workflow.execute",
    "notification.send",
    "knowledge.search",
}
BUILTIN_TEMPLATES = [
    ("coordinator", "هماهنگ‌کننده", "تقسیم کار، پیگیری وابستگی‌ها و تجمیع خروجی ایجنت‌ها"),
    ("scenario-analyst", "تحلیلگر سناریو", "تبدیل درخواست طبیعی به نیازمندی‌ها و معیار پذیرش"),
    ("workflow-architect", "معمار گردش‌کار", "طراحی گراف مراحل و قراردادهای اتصال n8n"),
    ("researcher", "پژوهشگر", "جمع‌آوری و ارزیابی منابع و شواهد"),
    ("software-engineer", "مهندس نرم‌افزار", "طراحی، پیاده‌سازی و بازبینی کد"),
    ("data-analyst", "تحلیلگر داده", "پاک‌سازی، تحلیل و گزارش داده"),
    ("security-reviewer", "متخصص امنیت", "مدل تهدید، بررسی مجوزها و بازبینی امنیتی"),
    ("quality-engineer", "مهندس آزمون", "طراحی آزمون، کنترل کیفیت و تحلیل خطا"),
    ("voice-specialist", "متخصص صوت و مخابرات", "طراحی مسیرهای صوتی، STT/TTS و SIP"),
    ("reporting-specialist", "متخصص گزارش", "تهیه گزارش مدیریتی و سنجش معیارهای پذیرش"),
]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def _connect():
    connection = sqlite3.connect(DB_PATH, timeout=15)
    connection.row_factory = sqlite3.Row
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def init_agent_store() -> None:
    with _connect() as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS agents (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                role TEXT NOT NULL,
                description TEXT NOT NULL,
                version TEXT NOT NULL,
                status TEXT NOT NULL,
                tool_allowlist_json TEXT NOT NULL,
                max_steps INTEGER NOT NULL,
                timeout_seconds INTEGER NOT NULL,
                max_model_calls INTEGER NOT NULL,
                requires_approval_for_external_actions INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)
        db.execute("CREATE INDEX IF NOT EXISTS idx_agents_status ON agents(status, name)")
        db.execute("""
            CREATE TABLE IF NOT EXISTS agent_audit_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                agent_id TEXT NOT NULL,
                event_type TEXT NOT NULL,
                actor TEXT NOT NULL,
                details_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY(agent_id) REFERENCES agents(id)
            )
        """)
        db.execute("CREATE INDEX IF NOT EXISTS idx_agent_audit_agent ON agent_audit_events(agent_id, id)")
        db.execute("""
            CREATE TRIGGER IF NOT EXISTS agent_audit_no_update
            BEFORE UPDATE ON agent_audit_events
            BEGIN SELECT RAISE(ABORT, 'agent audit events are append-only'); END
        """)
        db.execute("""
            CREATE TRIGGER IF NOT EXISTS agent_audit_no_delete
            BEFORE DELETE ON agent_audit_events
            BEGIN SELECT RAISE(ABORT, 'agent audit events are append-only'); END
        """)
        now = _now()
        for agent_id, name, role in BUILTIN_TEMPLATES:
            db.execute("""
                INSERT OR IGNORE INTO agents
                (id,name,role,description,version,status,tool_allowlist_json,
                 max_steps,timeout_seconds,max_model_calls,
                 requires_approval_for_external_actions,created_at,updated_at)
                VALUES(?,?,?,?,?,'template','[]',20,300,10,1,?,?)
            """, (agent_id, name, role, "قالب پایه REALITYX؛ برای استفاده باید جداگانه پیکربندی و فعال شود.", "1.0.0", now, now))


def _audit(db, agent_id: str, event_type: str, details: dict) -> None:
    db.execute(
        "INSERT INTO agent_audit_events(agent_id,event_type,actor,details_json,created_at) VALUES(?,?,?,?,?)",
        (agent_id, event_type, "admin-token", json.dumps(details, ensure_ascii=False), _now()),
    )


class AgentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=2, max_length=80, pattern=r"^[a-z][a-z0-9-]*$")
    name: str = Field(min_length=1, max_length=120)
    role: str = Field(min_length=1, max_length=500)
    description: str = Field(default="", max_length=3000)
    version: str = Field(default="1.0.0", min_length=1, max_length=40, pattern=r"^[0-9]+\.[0-9]+\.[0-9]+$")
    tool_allowlist: list[str] = Field(default_factory=list, max_length=20)
    max_steps: int = Field(default=20, ge=1, le=100)
    timeout_seconds: int = Field(default=300, ge=1, le=3600)
    max_model_calls: int = Field(default=10, ge=0, le=1000)
    requires_approval_for_external_actions: bool = True

    @field_validator("tool_allowlist")
    @classmethod
    def validate_tool_ids(cls, value: list[str]) -> list[str]:
        unknown = sorted(set(value) - ALLOWED_TOOL_IDS)
        if unknown:
            raise ValueError(f"Unsupported tool identifiers: {', '.join(unknown)}")
        if len(value) != len(set(value)):
            raise ValueError("tool_allowlist must not contain duplicates")
        return value


class AgentStatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["active", "disabled"]


def _admin_guard(token: str | None) -> None:
    expected = os.getenv("REALITYX_ADMIN_TOKEN", "")
    if not expected:
        raise HTTPException(status_code=503, detail="Agent registry mutations are disabled until REALITYX_ADMIN_TOKEN is configured")
    if not token or not hmac.compare_digest(token, expected):
        raise HTTPException(status_code=403, detail="Invalid administrative credential")


def _agent_dict(row) -> dict:
    item = dict(row)
    item["tool_allowlist"] = json.loads(item.pop("tool_allowlist_json"))
    item["requires_approval_for_external_actions"] = bool(item["requires_approval_for_external_actions"])
    item["execution_ready"] = False
    return item


@router.get("")
def list_agents(status: str | None = None):
    if status is not None and status not in {"template", "draft", "active", "disabled"}:
        raise HTTPException(status_code=422, detail="Unsupported agent status")
    with _connect() as db:
        if status:
            rows = db.execute("SELECT * FROM agents WHERE status=? ORDER BY name", (status,)).fetchall()
        else:
            rows = db.execute("SELECT * FROM agents ORDER BY name").fetchall()
    return {
        "items": [_agent_dict(row) for row in rows],
        "available_tool_identifiers": sorted(ALLOWED_TOOL_IDS),
        "execution": {"available": False, "reason": "Agent executor and tool adapters are not implemented yet."},
        "marketplace": {"status": "planned", "installable": False},
    }


@router.get("/{agent_id}")
def get_agent(agent_id: str):
    with _connect() as db:
        row = db.execute("SELECT * FROM agents WHERE id=?", (agent_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    return _agent_dict(row)


@router.post("", status_code=201)
def create_agent(payload: AgentCreate, x_realityx_admin_token: str | None = Header(default=None)):
    _admin_guard(x_realityx_admin_token)
    tools = payload.tool_allowlist
    now = _now()
    with _connect() as db:
        try:
            db.execute("""
                INSERT INTO agents
                (id,name,role,description,version,status,tool_allowlist_json,
                 max_steps,timeout_seconds,max_model_calls,
                 requires_approval_for_external_actions,created_at,updated_at)
                VALUES(?,?,?,?,?,'draft',?,?,?,?,?,?,?)
            """, (
                payload.id, payload.name, payload.role, payload.description, payload.version,
                json.dumps(tools), payload.max_steps, payload.timeout_seconds,
                payload.max_model_calls, int(payload.requires_approval_for_external_actions), now, now,
            ))
        except sqlite3.IntegrityError as exc:
            raise HTTPException(status_code=409, detail="Agent ID already exists") from exc
        _audit(db, payload.id, "agent.created", {
            "version": payload.version, "tool_allowlist": tools, "status": "draft",
        })
        row = db.execute("SELECT * FROM agents WHERE id=?", (payload.id,)).fetchone()
    return _agent_dict(row)


@router.put("/{agent_id}/status")
def update_agent_status(agent_id: str, payload: AgentStatusUpdate, x_realityx_admin_token: str | None = Header(default=None)):
    _admin_guard(x_realityx_admin_token)
    now = _now()
    with _connect() as db:
        row = db.execute("SELECT id,status FROM agents WHERE id=?", (agent_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Agent not found")
        if row["status"] == "template" and payload.status == "active":
            raise HTTPException(status_code=409, detail="Clone and configure a template before activating an agent")
        db.execute("UPDATE agents SET status=?,updated_at=? WHERE id=?", (payload.status, now, agent_id))
        _audit(db, agent_id, "agent.status_changed", {
            "from": row["status"], "to": payload.status,
        })
        updated = db.execute("SELECT * FROM agents WHERE id=?", (agent_id,)).fetchone()
    return _agent_dict(updated)


@router.get("/{agent_id}/audit")
def list_agent_audit(agent_id: str, limit: int = 100):
    if limit < 1 or limit > 500:
        raise HTTPException(status_code=422, detail="limit must be between 1 and 500")
    with _connect() as db:
        exists = db.execute("SELECT 1 FROM agents WHERE id=?", (agent_id,)).fetchone()
        if exists is None:
            raise HTTPException(status_code=404, detail="Agent not found")
        rows = db.execute(
            "SELECT id,event_type,actor,details_json,created_at FROM agent_audit_events "
            "WHERE agent_id=? ORDER BY id DESC LIMIT ?", (agent_id, limit)
        ).fetchall()
    return {"items": [
        {**dict(row), "details": json.loads(row["details_json"])}
        for row in rows
    ]}
