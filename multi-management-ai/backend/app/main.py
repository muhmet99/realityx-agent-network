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


class LearningAttemptCreate(BaseModel):
    user_id: UUID | None = None
    conversation_id: UUID | None = None
    lesson_id: UUID
    answer: str = Field(min_length=1, max_length=20000)
    score: float = Field(ge=0, le=100)
    feedback: str = Field(min_length=1, max_length=12000)
    strengths: list[str] = Field(default_factory=list)
    improvements: list[str] = Field(default_factory=list)


class TaskUpdate(BaseModel):
    status: str = Field(pattern="^(queued|running|blocked|completed|failed|cancelled)$")
    result: dict[str, Any] = Field(default_factory=dict)


class AuditEventCreate(BaseModel):
    event_type: str = Field(min_length=2, max_length=120)
    entity_type: str | None = Field(default=None, max_length=80)
    entity_id: str | None = Field(default=None, max_length=160)
    details: dict[str, Any] = Field(default_factory=dict)


class TaskCreate(BaseModel):
    assigned_agent: str = Field(min_length=2, max_length=80)
    task_type: str = Field(min_length=2, max_length=80)
    title: str = Field(min_length=1, max_length=240)
    input: dict[str, Any] = Field(default_factory=dict)
    priority: int = Field(default=3, ge=1, le=5)


@app.get("/health")
def health():
    with db() as conn:
        conn.execute("SELECT 1")
    return {"ok": True, "database": "connected"}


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



@app.get("/v1/learning/courses", dependencies=[Depends(require_token)])
def list_learning_courses():
    with db() as conn:
        rows = conn.execute(
            """SELECT c.course_key, c.title, c.description, c.level,
                      COUNT(l.id) AS lesson_count
               FROM learning_courses c
               LEFT JOIN learning_lessons l ON l.course_id=c.id
               WHERE c.published=true
               GROUP BY c.id ORDER BY c.title"""
        ).fetchall()
    return {"items": [
        {"course_key": r[0], "title": r[1], "description": r[2], "level": r[3], "lesson_count": r[4]}
        for r in rows
    ]}


@app.get("/v1/learning/courses/{course_key}/lessons", dependencies=[Depends(require_token)])
def list_course_lessons(course_key: str):
    with db() as conn:
        rows = conn.execute(
            """SELECT l.id, l.lesson_number, l.title, l.objectives,
                      l.lesson_content, l.exercise, l.rubric
               FROM learning_lessons l
               JOIN learning_courses c ON c.id=l.course_id
               WHERE c.course_key=%s AND c.published=true
               ORDER BY l.lesson_number""",
            (course_key,),
        ).fetchall()
    return {"items": [
        {"id": str(r[0]), "lesson_number": r[1], "title": r[2], "objectives": r[3],
         "lesson_content": r[4], "exercise": r[5], "rubric": r[6]}
        for r in rows
    ]}


@app.get("/v1/learning/progress/{user_id}", dependencies=[Depends(require_token)])
def get_learning_progress(user_id: UUID):
    with db() as conn:
        rows = conn.execute(
            """SELECT c.course_key, c.title, p.current_lesson_number,
                      p.mastery_level, p.status, p.last_activity_at
               FROM learning_progress p
               JOIN learning_courses c ON c.id=p.course_id
               WHERE p.user_id=%s ORDER BY p.last_activity_at DESC""",
            (user_id,),
        ).fetchall()
    return {"items": [
        {"course_key": r[0], "title": r[1], "current_lesson_number": r[2],
         "mastery_level": float(r[3]), "status": r[4], "last_activity_at": r[5]}
        for r in rows
    ]}


@app.post("/v1/learning/attempts", dependencies=[Depends(require_token)])
def save_learning_attempt(payload: LearningAttemptCreate):
    if payload.user_id is None and payload.conversation_id is None:
        raise HTTPException(status_code=400, detail="user_id or conversation_id is required")
    with db() as conn:
        user_id = payload.user_id
        if payload.conversation_id is not None:
            conversation = conn.execute("SELECT user_id FROM conversations WHERE id=%s", (payload.conversation_id,)).fetchone()
            if not conversation:
                raise HTTPException(status_code=404, detail="Conversation not found")
            if user_id is not None and user_id != conversation[0]:
                raise HTTPException(status_code=403, detail="Conversation does not belong to user")
            user_id = conversation[0]
        lesson = conn.execute(
            """SELECT l.course_id, l.lesson_number,
                      (SELECT COALESCE(MAX(all_lessons.lesson_number), 1)
                       FROM learning_lessons AS all_lessons
                       WHERE all_lessons.course_id=l.course_id) AS final_lesson_number
               FROM learning_lessons AS l WHERE l.id=%s""",
            (payload.lesson_id,),
        ).fetchone()
        if not lesson:
            raise HTTPException(status_code=404, detail="Lesson not found")
        attempt = conn.execute(
            """INSERT INTO learning_attempts
                 (user_id, lesson_id, answer, score, feedback, strengths, improvements, evaluated_at)
               VALUES (%s,%s,%s,%s,%s,%s,%s,now())
               RETURNING id, created_at""",
            (user_id, payload.lesson_id, payload.answer, payload.score,
             payload.feedback, Jsonb(payload.strengths), Jsonb(payload.improvements)),
        ).fetchone()
        next_lesson = min(lesson[1] + 1, lesson[2]) if payload.score >= 70 else lesson[1]
        status = "completed" if lesson[1] >= lesson[2] and payload.score >= 70 else "in_progress"
        progress = conn.execute(
            """INSERT INTO learning_progress
                 (user_id, course_id, current_lesson_number, mastery_level, status, last_activity_at)
               VALUES (%s,%s,%s,%s,%s,now())
               ON CONFLICT (user_id, course_id) DO UPDATE SET
                 current_lesson_number=GREATEST(learning_progress.current_lesson_number, EXCLUDED.current_lesson_number),
                 mastery_level=GREATEST(learning_progress.mastery_level, EXCLUDED.mastery_level),
                 status=CASE WHEN learning_progress.status='completed' THEN 'completed'
                             WHEN EXCLUDED.status='completed' THEN 'completed'
                             ELSE 'in_progress' END,
                 last_activity_at=now()
               RETURNING current_lesson_number, mastery_level, status""",
            (user_id, lesson[0], next_lesson, payload.score, status),
        ).fetchone()
    return {
        "attempt_id": str(attempt[0]), "created_at": attempt[1],
        "progress": {"current_lesson_number": progress[0],
                     "mastery_level": float(progress[1]), "status": progress[2]},
    }



@app.post("/v1/audit-events", dependencies=[Depends(require_token)])
def create_audit_event(payload: AuditEventCreate):
    with db() as conn:
        row = conn.execute(
            """INSERT INTO audit_events (event_type, entity_type, entity_id, details)
               VALUES (%s,%s,%s,%s) RETURNING id, created_at""",
            (payload.event_type, payload.entity_type, payload.entity_id, Jsonb(payload.details)),
        ).fetchone()
    return {"id": row[0], "created_at": row[1]}



@app.patch("/v1/tasks/{task_id}", dependencies=[Depends(require_token)])
def update_task(task_id: UUID, payload: TaskUpdate):
    with db() as conn:
        row = conn.execute(
            """UPDATE agent_tasks
               SET status=%s, result=%s, updated_at=now()
               WHERE id=%s
               RETURNING id, assigned_agent, title, status, result, updated_at""",
            (payload.status, Jsonb(payload.result), task_id),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Task not found")
    return {"id": str(row[0]), "assigned_agent": row[1], "title": row[2],
            "status": row[3], "result": row[4], "updated_at": row[5]}
