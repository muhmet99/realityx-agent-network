from __future__ import annotations

import hmac
import os
from contextlib import contextmanager
from typing import Any
from uuid import UUID

import psycopg
from fastapi import Depends, FastAPI, Header, HTTPException, Query
from pydantic import BaseModel, Field
from psycopg.types.json import Jsonb

DATABASE_URL = os.environ.get("DATABASE_URL", "")
INTERNAL_API_TOKEN = os.environ.get("INTERNAL_API_TOKEN", "")

app = FastAPI(
    title="MULTI MANAGEMENT AI API",
    version="0.1.0",
    description="Persian-first management and learning platform API",
)


def require_token(authorization: str | None = Header(default=None)) -> None:
    if not INTERNAL_API_TOKEN:
        raise HTTPException(status_code=503, detail="API authentication is not configured")
    scheme, _, supplied = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not supplied or not hmac.compare_digest(supplied, INTERNAL_API_TOKEN):
        raise HTTPException(status_code=401, detail="Invalid bearer token")


@contextmanager
def db():
    if not DATABASE_URL:
        raise HTTPException(status_code=503, detail="Database is not configured")
    try:
        with psycopg.connect(DATABASE_URL) as conn:
            yield conn
    except HTTPException:
        raise
    except psycopg.Error as exc:
        raise HTTPException(status_code=503, detail="Database operation failed") from exc


class UserCreate(BaseModel):
    display_name: str = Field(min_length=1, max_length=160)
    email: str | None = Field(default=None, max_length=320)
    role: str = Field(default="owner", pattern="^(owner|admin|manager|member|student)$")


class ConversationCreate(BaseModel):
    user_id: UUID
    agent_key: str = Field(min_length=2, max_length=80)
    title: str | None = Field(default=None, max_length=240)


class MessageCreate(BaseModel):
    role: str = Field(pattern="^(user|assistant|tool)$")
    content: str = Field(min_length=1, max_length=30000)
    metadata: dict[str, Any] = Field(default_factory=dict)


class ProgressUpdate(BaseModel):
    user_id: UUID
    course_key: str = Field(min_length=2, max_length=100)
    current_lesson_number: int = Field(default=1, ge=1)
    mastery_level: float = Field(default=0, ge=0, le=100)
    status: str = Field(default="in_progress", pattern="^(not_started|in_progress|completed|paused)$")


class TaskCreate(BaseModel):
    assigned_agent: str = Field(min_length=2, max_length=80)
    task_type: str = Field(min_length=2, max_length=80)
    title: str = Field(min_length=1, max_length=240)
    input: dict[str, Any] = Field(default_factory=dict)
    priority: int = Field(default=3, ge=1, le=5)


@app.get("/health")
def health():
    if not DATABASE_URL:
        return {"ok": False, "database": "not_configured"}
    try:
        with db() as conn:
            conn.execute("SELECT 1")
        return {"ok": True, "database": "connected"}
    except HTTPException:
        return {"ok": False, "database": "unavailable"}


@app.post("/v1/users", dependencies=[Depends(require_token)])
def create_user(payload: UserCreate):
    with db() as conn:
        row = conn.execute(
            """INSERT INTO app_users (display_name, email, role)
               VALUES (%s, %s, %s)
               ON CONFLICT (email) DO UPDATE SET
                 display_name = EXCLUDED.display_name,
                 updated_at = now()
               RETURNING id, display_name, email, role, created_at""",
            (payload.display_name, payload.email, payload.role),
        ).fetchone()
        conn.execute(
            "INSERT INTO audit_events (event_type, entity_type, entity_id) VALUES (%s,%s,%s)",
            ("user.created_or_updated", "app_user", str(row[0])),
        )
    return {"id": str(row[0]), "display_name": row[1], "email": row[2], "role": row[3], "created_at": row[4]}


@app.post("/v1/conversations", dependencies=[Depends(require_token)])
def create_conversation(payload: ConversationCreate):
    with db() as conn:
        exists = conn.execute("SELECT 1 FROM app_users WHERE id=%s", (payload.user_id,)).fetchone()
        if not exists:
            raise HTTPException(status_code=404, detail="User not found")
        row = conn.execute(
            """INSERT INTO conversations (user_id, agent_key, title)
               VALUES (%s,%s,%s) RETURNING id, agent_key, title, created_at""",
            (payload.user_id, payload.agent_key, payload.title),
        ).fetchone()
    return {"id": str(row[0]), "agent_key": row[1], "title": row[2], "created_at": row[3]}


@app.post("/v1/conversations/{conversation_id}/messages", dependencies=[Depends(require_token)])
def add_message(conversation_id: UUID, payload: MessageCreate):
    with db() as conn:
        row = conn.execute(
            """INSERT INTO conversation_messages (conversation_id, role, content, metadata)
               VALUES (%s,%s,%s,%s) RETURNING id, created_at""",
            (conversation_id, payload.role, payload.content, Jsonb(payload.metadata)),
        ).fetchone()
        conn.execute("UPDATE conversations SET updated_at=now() WHERE id=%s", (conversation_id,))
    return {"id": row[0], "created_at": row[1]}


@app.get("/v1/conversations/{conversation_id}/messages", dependencies=[Depends(require_token)])
def list_messages(conversation_id: UUID, limit: int = Query(default=50, ge=1, le=200)):
    with db() as conn:
        rows = conn.execute(
            """SELECT id, role, content, metadata, created_at
               FROM conversation_messages WHERE conversation_id=%s
               ORDER BY created_at DESC LIMIT %s""",
            (conversation_id, limit),
        ).fetchall()
    return {"items": [
        {"id": r[0], "role": r[1], "content": r[2], "metadata": r[3], "created_at": r[4]}
        for r in reversed(rows)
    ]}


@app.put("/v1/learning/progress", dependencies=[Depends(require_token)])
def save_learning_progress(payload: ProgressUpdate):
    with db() as conn:
        course = conn.execute("SELECT id FROM learning_courses WHERE course_key=%s", (payload.course_key,)).fetchone()
        if not course:
            raise HTTPException(status_code=404, detail="Course not found")
        row = conn.execute(
            """INSERT INTO learning_progress
                 (user_id, course_id, current_lesson_number, mastery_level, status, last_activity_at)
               VALUES (%s,%s,%s,%s,%s,now())
               ON CONFLICT (user_id, course_id) DO UPDATE SET
                 current_lesson_number=EXCLUDED.current_lesson_number,
                 mastery_level=EXCLUDED.mastery_level,
                 status=EXCLUDED.status,
                 last_activity_at=now()
               RETURNING id, current_lesson_number, mastery_level, status, last_activity_at""",
            (payload.user_id, course[0], payload.current_lesson_number, payload.mastery_level, payload.status),
        ).fetchone()
    return {"id": str(row[0]), "current_lesson_number": row[1], "mastery_level": float(row[2]), "status": row[3], "last_activity_at": row[4]}


@app.post("/v1/tasks", dependencies=[Depends(require_token)])
def create_task(payload: TaskCreate):
    with db() as conn:
        row = conn.execute(
            """INSERT INTO agent_tasks (assigned_agent, task_type, title, input, priority)
               VALUES (%s,%s,%s,%s,%s)
               RETURNING id, assigned_agent, task_type, title, status, priority, created_at""",
            (payload.assigned_agent, payload.task_type, payload.title, psycopg.types.json.Jsonb(payload.input), payload.priority),
        ).fetchone()
    return {"id": str(row[0]), "assigned_agent": row[1], "task_type": row[2], "title": row[3], "status": row[4], "priority": row[5], "created_at": row[6]}


@app.get("/v1/tasks", dependencies=[Depends(require_token)])
def list_tasks(status: str | None = None, limit: int = Query(default=50, ge=1, le=200)):
    with db() as conn:
        if status:
            rows = conn.execute(
                """SELECT id, assigned_agent, task_type, title, status, priority, created_at
                   FROM agent_tasks WHERE status=%s ORDER BY created_at DESC LIMIT %s""",
                (status, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                """SELECT id, assigned_agent, task_type, title, status, priority, created_at
                   FROM agent_tasks ORDER BY created_at DESC LIMIT %s""",
                (limit,),
            ).fetchall()
    return {"items": [
        {"id": str(r[0]), "assigned_agent": r[1], "task_type": r[2], "title": r[3], "status": r[4], "priority": r[5], "created_at": r[6]}
        for r in rows
    ]}
