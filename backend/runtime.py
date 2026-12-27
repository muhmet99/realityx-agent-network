"""Durable automation run control plane.

This module records run intent, approval decisions and audit events. It does not
execute steps or call external tools; execution is deliberately gated for a
later, separately authorized runtime.
"""
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field

DATA_DIR = Path(os.getenv("REALITYX_DATA_DIR", str(Path(__file__).resolve().parent.parent / "data")))
DATA_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA_DIR / "realityx.sqlite3"
router = APIRouter(prefix="/v1/automation/runs", tags=["automation-runs"])


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def _connect():
    connection = sqlite3.connect(DB_PATH, timeout=15)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def init_run_store() -> None:
    with _connect() as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS automation_runs (
                id TEXT PRIMARY KEY,
                scenario_id TEXT NOT NULL,
                scenario_version INTEGER NOT NULL,
                status TEXT NOT NULL,
                input_json TEXT NOT NULL,
                idempotency_key TEXT UNIQUE,
                requested_by TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                error TEXT,
                worker_id TEXT,
                lease_token_hash TEXT,
                lease_expires_at TEXT,
                cancel_requested_at TEXT
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS automation_run_steps (
                id TEXT PRIMARY KEY,
                run_id TEXT NOT NULL,
                step_id TEXT NOT NULL,
                position INTEGER NOT NULL,
                status TEXT NOT NULL,
                attempt INTEGER NOT NULL DEFAULT 0,
                output_json TEXT,
                error TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE(run_id, step_id),
                FOREIGN KEY(run_id) REFERENCES automation_runs(id) ON DELETE CASCADE
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS automation_approvals (
                id TEXT PRIMARY KEY,
                run_id TEXT NOT NULL,
                step_id TEXT,
                status TEXT NOT NULL,
                requested_by TEXT NOT NULL,
                decided_by TEXT,
                reason TEXT,
                created_at TEXT NOT NULL,
                decided_at TEXT,
                FOREIGN KEY(run_id) REFERENCES automation_runs(id) ON DELETE CASCADE
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS automation_audit_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id TEXT NOT NULL,
                event_type TEXT NOT NULL,
                actor TEXT NOT NULL,
                details_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY(run_id) REFERENCES automation_runs(id) ON DELETE CASCADE
            )
        """)
        columns = {row["name"] for row in db.execute("PRAGMA table_info(automation_runs)")}
        for name in ("worker_id", "lease_token_hash", "lease_expires_at", "cancel_requested_at"):
            if name not in columns:
                db.execute(f"ALTER TABLE automation_runs ADD COLUMN {name} TEXT")
        db.execute("CREATE INDEX IF NOT EXISTS idx_automation_runs_created ON automation_runs(created_at DESC)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_automation_steps_run ON automation_run_steps(run_id, position)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_automation_approvals_run ON automation_approvals(run_id, status)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_automation_audit_run ON automation_audit_events(run_id, id)")
        db.execute("""
            CREATE TRIGGER IF NOT EXISTS automation_audit_no_update
            BEFORE UPDATE ON automation_audit_events
            BEGIN SELECT RAISE(ABORT, 'audit events are append-only'); END
        """)
        db.execute("""
            CREATE TRIGGER IF NOT EXISTS automation_audit_no_delete
            BEFORE DELETE ON automation_audit_events
            BEGIN SELECT RAISE(ABORT, 'audit events are append-only'); END
        """)


class RunCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scenario_id: str = Field(min_length=1, max_length=80)
    input_data: dict = Field(default_factory=dict)
    requested_by: str = Field(default="local-user", min_length=1, max_length=120)


class WorkerClaim(BaseModel):
    model_config = ConfigDict(extra="forbid")
    worker_id: str = Field(min_length=1, max_length=120)
    lease_seconds: int = Field(default=120, ge=30, le=900)


class WorkerHeartbeat(BaseModel):
    model_config = ConfigDict(extra="forbid")
    worker_id: str = Field(min_length=1, max_length=120)
    lease_token: str = Field(min_length=32, max_length=256)
    lease_seconds: int = Field(default=120, ge=30, le=900)


class WorkerStepReport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["running", "succeeded", "failed"]
    output: dict = Field(default_factory=dict)
    error: str = Field(default="", max_length=2000)
    worker_id: str = Field(min_length=1, max_length=120)
    lease_token: str = Field(min_length=32, max_length=256)


class ApprovalDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["approved", "rejected"]
    decided_by: str = Field(default="local-user", min_length=1, max_length=120)
    reason: str = Field(default="", max_length=2000)


def _audit(db, run_id: str, event_type: str, actor: str, details: dict) -> None:
    db.execute(
        "INSERT INTO automation_audit_events(run_id,event_type,actor,details_json,created_at) VALUES(?,?,?,?,?)",
        (run_id, event_type, actor, json.dumps(details, ensure_ascii=False), _now()),
    )


def _get_run_or_404(db, run_id: str):
    row = db.execute("SELECT * FROM automation_runs WHERE id=?", (run_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Run not found")
    return row


def _run_detail(db, run_id: str) -> dict:
    run = dict(_get_run_or_404(db, run_id))
    run.pop("lease_token_hash", None)
    run["input_data"] = json.loads(run.pop("input_json"))
    run["steps"] = [dict(row) for row in db.execute(
        "SELECT id,step_id,position,status,attempt,output_json,error,created_at,updated_at "
        "FROM automation_run_steps WHERE run_id=? ORDER BY position", (run_id,)
    ).fetchall()]
    for step in run["steps"]:
        step["output"] = json.loads(step.pop("output_json")) if step["output_json"] else None
    run["approvals"] = [dict(row) for row in db.execute(
        "SELECT id,step_id,status,requested_by,decided_by,reason,created_at,decided_at "
        "FROM automation_approvals WHERE run_id=? ORDER BY created_at", (run_id,)
    ).fetchall()]
    run["audit"] = [
        {**dict(row), "details": json.loads(row["details_json"])}
        for row in db.execute(
            "SELECT id,event_type,actor,details_json,created_at FROM automation_audit_events "
            "WHERE run_id=? ORDER BY id", (run_id,)
        ).fetchall()
    ]
    return run


def _approval_targets(spec: dict) -> list[str | None]:
    policy = spec.get("approval_policy", "high_impact")
    risk = spec.get("risk_level", "low")
    steps = spec.get("steps", [])
    if policy == "every_step":
        return [step["id"] for step in steps]
    if risk in {"high", "critical"}:
        return [None]
    if policy == "high_impact":
        return [step["id"] for step in steps if step.get("kind") in {"http", "notification", "approval"}]
    return []


@router.post("", status_code=201)
def create_run(payload: RunCreate, idempotency_key: str | None = Header(default=None, alias="Idempotency-Key")):
    if idempotency_key is not None and (not idempotency_key.strip() or len(idempotency_key) > 200):
        raise HTTPException(status_code=422, detail="Idempotency-Key must contain 1 to 200 characters")
    # Import here to avoid coupling the scenario-definition module to run storage.
    from automation import ScenarioSpec, _scenario_row, validate_agent_references

    scenario = _scenario_row(payload.scenario_id)
    if scenario["status"] != "validated":
        raise HTTPException(status_code=409, detail="Scenario must be validated before a run can be created")
    with _connect() as db:
        if idempotency_key:
            existing = db.execute("SELECT id FROM automation_runs WHERE idempotency_key=?", (idempotency_key,)).fetchone()
            if existing:
                return _run_detail(db, existing["id"])
        version = db.execute(
            "SELECT spec_json,validation_json FROM automation_scenario_versions WHERE scenario_id=? AND version=?",
            (payload.scenario_id, scenario["current_version"]),
        ).fetchone()
        if version is None or not version["validation_json"] or not json.loads(version["validation_json"]).get("valid"):
            raise HTTPException(status_code=409, detail="Current scenario version has not passed graph validation")
        spec = json.loads(version["spec_json"])
        agent_errors = validate_agent_references(ScenarioSpec.model_validate(spec))
        if agent_errors:
            raise HTTPException(status_code=409, detail={
                "message": "One or more assigned agents are no longer active",
                "errors": agent_errors,
            })
        targets = _approval_targets(spec)
        run_id = str(uuid.uuid4())
        now = _now()
        status = "awaiting_approval" if targets else "queued"
        db.execute(
            "INSERT INTO automation_runs "
            "(id,scenario_id,scenario_version,status,input_json,idempotency_key,requested_by,created_at,updated_at,error) "
            "VALUES(?,?,?,?,?,?,?,?,?,?)",
            (run_id, payload.scenario_id, scenario["current_version"], status,
             json.dumps(payload.input_data, ensure_ascii=False), idempotency_key,
             payload.requested_by, now, now, None),
        )
        for position, step in enumerate(spec["steps"]):
            step_status = "awaiting_approval" if step["id"] in targets else ("blocked" if targets else "pending")
            db.execute(
                "INSERT INTO automation_run_steps(id,run_id,step_id,position,status,created_at,updated_at) "
                "VALUES(?,?,?,?,?,?,?)",
                (str(uuid.uuid4()), run_id, step["id"], position, step_status, now, now),
            )
        for step_id in targets:
            db.execute(
                "INSERT INTO automation_approvals(id,run_id,step_id,status,requested_by,created_at) "
                "VALUES(?,?,?,'pending',?,?)",
                (str(uuid.uuid4()), run_id, step_id, payload.requested_by, now),
            )
        _audit(db, run_id, "run.created", payload.requested_by, {
            "scenario_id": payload.scenario_id, "scenario_version": scenario["current_version"],
            "approval_count": len(targets), "status": status,
        })
        return _run_detail(db, run_id)



def _require_worker_token(provided: str | None) -> None:
    expected = os.getenv("REALITYX_WORKER_TOKEN", "")
    if not expected:
        raise HTTPException(status_code=503, detail="Worker access is disabled: REALITYX_WORKER_TOKEN is not configured")
    if not provided or not hmac.compare_digest(provided, expected):
        raise HTTPException(status_code=403, detail="Invalid worker credentials")


def _lease_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


@router.post("/worker/claim")
def claim_run(payload: WorkerClaim, worker_token: str | None = Header(default=None, alias="X-Realityx-Worker-Token")):
    _require_worker_token(worker_token)
    with _connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT r.id FROM automation_runs r WHERE r.status='queued' "
            "AND NOT EXISTS (SELECT 1 FROM automation_approvals a "
            "WHERE a.run_id=r.id AND a.status IN ('pending','rejected')) "
            "ORDER BY r.created_at,r.id LIMIT 1"
        ).fetchone()
        if row is None:
            return {"claimed": False, "run": None}
        run_id = row["id"]
        lease_token = secrets.token_urlsafe(32)
        now = datetime.now(timezone.utc)
        expires = (now + timedelta(seconds=payload.lease_seconds)).isoformat()
        changed = db.execute(
            "UPDATE automation_runs SET status='leased',worker_id=?,lease_token_hash=?,lease_expires_at=?,updated_at=? "
            "WHERE id=? AND status='queued'",
            (payload.worker_id, _lease_hash(lease_token), expires, now.isoformat(), run_id),
        ).rowcount
        if changed != 1:
            return {"claimed": False, "run": None}
        _audit(db, run_id, "run.leased", payload.worker_id, {"lease_expires_at": expires, "lease_seconds": payload.lease_seconds})
        return {"claimed": True, "lease_token": lease_token, "lease_expires_at": expires, "run": _run_detail(db, run_id)}


@router.post("/worker/{run_id}/heartbeat")
def heartbeat_run(run_id: str, payload: WorkerHeartbeat, worker_token: str | None = Header(default=None, alias="X-Realityx-Worker-Token")):
    _require_worker_token(worker_token)
    with _connect() as db:
        db.execute("BEGIN IMMEDIATE")
        run = _get_run_or_404(db, run_id)
        if run["status"] not in {"leased", "running"} or run["worker_id"] != payload.worker_id:
            raise HTTPException(status_code=409, detail="Run is not leased to this worker")
        now = datetime.now(timezone.utc)
        if not run["lease_expires_at"] or datetime.fromisoformat(run["lease_expires_at"]) <= now:
            raise HTTPException(status_code=409, detail="Worker lease has expired; explicit recovery is required")
        if not run["lease_token_hash"] or not hmac.compare_digest(run["lease_token_hash"], _lease_hash(payload.lease_token)):
            raise HTTPException(status_code=403, detail="Invalid lease token")
        expires = (now + timedelta(seconds=payload.lease_seconds)).isoformat()
        db.execute("UPDATE automation_runs SET lease_expires_at=?,updated_at=? WHERE id=?", (expires, now.isoformat(), run_id))
        _audit(db, run_id, "run.lease_heartbeat", payload.worker_id, {"lease_expires_at": expires, "lease_seconds": payload.lease_seconds})
        return {
            "run_id": run_id,
            "status": run["status"],
            "lease_expires_at": expires,
            "cancel_requested": bool(run["cancel_requested_at"]),
        }


@router.post("/worker/{run_id}/steps/{step_id}/report")
def report_step(
    run_id: str,
    step_id: str,
    payload: WorkerStepReport,
    worker_token: str | None = Header(default=None, alias="X-Realityx-Worker-Token"),
):
    _require_worker_token(worker_token)
    encoded_output = json.dumps(payload.output, ensure_ascii=False, separators=(",", ":"))
    if len(encoded_output.encode("utf-8")) > 32768:
        raise HTTPException(status_code=413, detail="Step output exceeds the 32 KiB limit")
    with _connect() as db:
        db.execute("BEGIN IMMEDIATE")
        run = _get_run_or_404(db, run_id)
        if run["status"] not in {"leased", "running"} or run["worker_id"] != payload.worker_id:
            raise HTTPException(status_code=409, detail="Run is not leased to this worker")
        now = datetime.now(timezone.utc)
        if not run["lease_expires_at"] or datetime.fromisoformat(run["lease_expires_at"]) <= now:
            raise HTTPException(status_code=409, detail="Worker lease has expired; explicit recovery is required")
        if not run["lease_token_hash"] or not hmac.compare_digest(run["lease_token_hash"], _lease_hash(payload.lease_token)):
            raise HTTPException(status_code=403, detail="Invalid lease token")
        step = db.execute(
            "SELECT * FROM automation_run_steps WHERE run_id=? AND step_id=?", (run_id, step_id)
        ).fetchone()
        if step is None:
            raise HTTPException(status_code=404, detail="Step not found")
        current = step["status"]
        if payload.status == "running":
            if run["cancel_requested_at"] and current != "running":
                raise HTTPException(status_code=409, detail="Run cancellation has been requested; do not start another step")
            if current == "running":
                return {"run_id": run_id, "step_id": step_id, "status": "running", "attempt": step["attempt"]}
            if current != "pending":
                raise HTTPException(status_code=409, detail="Only pending steps can be started")
            version = db.execute(
                "SELECT spec_json FROM automation_scenario_versions WHERE scenario_id=? AND version=?",
                (run["scenario_id"], run["scenario_version"]),
            ).fetchone()
            spec = json.loads(version["spec_json"]) if version else {}
            spec_steps = {item["id"]: item for item in spec.get("steps", [])}
            dependencies = spec_steps.get(step_id, {}).get("depends_on", [])
            for dependency in dependencies:
                dependency_row = db.execute(
                    "SELECT status FROM automation_run_steps WHERE run_id=? AND step_id=?",
                    (run_id, dependency),
                ).fetchone()
                if dependency_row is None or dependency_row["status"] != "succeeded":
                    raise HTTPException(status_code=409, detail=f"Dependency '{dependency}' has not succeeded")
            attempt = step["attempt"] + 1
            db.execute(
                "UPDATE automation_run_steps SET status='running',attempt=?,updated_at=? WHERE id=?",
                (attempt, now.isoformat(), step["id"]),
            )
            db.execute("UPDATE automation_runs SET status='running',updated_at=? WHERE id=?", (now.isoformat(), run_id))
            _audit(db, run_id, "step.started", payload.worker_id, {"step_id": step_id, "attempt": attempt})
            return {"run_id": run_id, "step_id": step_id, "status": "running", "attempt": attempt}
        if current == payload.status:
            return {"run_id": run_id, "step_id": step_id, "status": current, "attempt": step["attempt"]}
        if current != "running":
            raise HTTPException(status_code=409, detail="Only running steps can be completed")
        db.execute(
            "UPDATE automation_run_steps SET status=?,output_json=?,error=?,updated_at=? WHERE id=?",
            (payload.status, encoded_output, payload.error or None, now.isoformat(), step["id"]),
        )
        _audit(db, run_id, "step." + payload.status, payload.worker_id, {"step_id": step_id})
        if payload.status == "failed":
            db.execute("UPDATE automation_runs SET status='failed',error=?,updated_at=? WHERE id=?", (payload.error or "Step failed", now.isoformat(), run_id))
            db.execute(
                "UPDATE automation_run_steps SET status='blocked',updated_at=? WHERE run_id=? AND status='pending'",
                (now.isoformat(), run_id),
            )
        elif run["cancel_requested_at"]:
            active = db.execute(
                "SELECT COUNT(*) AS count FROM automation_run_steps WHERE run_id=? AND status='running'",
                (run_id,),
            ).fetchone()["count"]
            if active == 0:
                db.execute(
                    "UPDATE automation_run_steps SET status='cancelled',updated_at=? WHERE run_id=? AND status IN ('pending','blocked','awaiting_approval')",
                    (now.isoformat(), run_id),
                )
                db.execute(
                    "UPDATE automation_runs SET status='cancelled',lease_token_hash=NULL,lease_expires_at=NULL,updated_at=? WHERE id=?",
                    (now.isoformat(), run_id),
                )
                _audit(db, run_id, "run.cancelled", payload.worker_id, {"acknowledged_after_step": step_id})
            else:
                db.execute("UPDATE automation_runs SET status='running',updated_at=? WHERE id=?", (now.isoformat(), run_id))
        else:
            remaining = db.execute(
                "SELECT COUNT(*) AS count FROM automation_run_steps WHERE run_id=? AND status!='succeeded'",
                (run_id,),
            ).fetchone()["count"]
            if remaining == 0:
                db.execute("UPDATE automation_runs SET status='succeeded',updated_at=? WHERE id=?", (now.isoformat(), run_id))
                _audit(db, run_id, "run.succeeded", payload.worker_id, {})
            else:
                db.execute("UPDATE automation_runs SET status='running',updated_at=? WHERE id=?", (now.isoformat(), run_id))
        return _run_detail(db, run_id)


@router.get("")
def list_runs(limit: int = 50):
    if limit < 1 or limit > 200:
        raise HTTPException(status_code=422, detail="limit must be between 1 and 200")
    with _connect() as db:
        rows = db.execute(
            "SELECT id,scenario_id,scenario_version,status,requested_by,created_at,updated_at,error "
            "FROM automation_runs ORDER BY created_at DESC LIMIT ?", (limit,)
        ).fetchall()
    return {"items": [dict(row) for row in rows]}


@router.get("/{run_id}")
def get_run(run_id: str):
    with _connect() as db:
        return _run_detail(db, run_id)


@router.post("/{run_id}/approvals/{approval_id}")
def decide_approval(run_id: str, approval_id: str, decision: ApprovalDecision):
    with _connect() as db:
        run = _get_run_or_404(db, run_id)
        if run["status"] != "awaiting_approval":
            raise HTTPException(status_code=409, detail="Run is not awaiting approval")
        approval = db.execute(
            "SELECT * FROM automation_approvals WHERE id=? AND run_id=?", (approval_id, run_id)
        ).fetchone()
        if approval is None:
            raise HTTPException(status_code=404, detail="Approval not found")
        if approval["status"] != "pending":
            raise HTTPException(status_code=409, detail="Approval has already been decided")
        now = _now()
        db.execute(
            "UPDATE automation_approvals SET status=?,decided_by=?,reason=?,decided_at=? WHERE id=?",
            (decision.decision, decision.decided_by, decision.reason, now, approval_id),
        )
        if approval["step_id"]:
            step_status = "approved" if decision.decision == "approved" else "rejected"
            db.execute(
                "UPDATE automation_run_steps SET status=?,updated_at=? WHERE run_id=? AND step_id=?",
                (step_status, now, run_id, approval["step_id"]),
            )
        _audit(db, run_id, "approval." + decision.decision, decision.decided_by, {
            "approval_id": approval_id, "step_id": approval["step_id"], "reason": decision.reason,
        })
        pending = db.execute(
            "SELECT COUNT(*) AS count FROM automation_approvals WHERE run_id=? AND status='pending'", (run_id,)
        ).fetchone()["count"]
        rejected = db.execute(
            "SELECT COUNT(*) AS count FROM automation_approvals WHERE run_id=? AND status='rejected'", (run_id,)
        ).fetchone()["count"]
        if rejected:
            db.execute("UPDATE automation_runs SET status='rejected',updated_at=? WHERE id=?", (now, run_id))
            db.execute(
                "UPDATE automation_approvals SET status='cancelled',decided_by=?,decided_at=? "
                "WHERE run_id=? AND status='pending'",
                (decision.decided_by, now, run_id),
            )
            db.execute(
                "UPDATE automation_run_steps SET status='blocked',updated_at=? "
                "WHERE run_id=? AND status IN ('pending','blocked','awaiting_approval')",
                (now, run_id),
            )
            _audit(db, run_id, "run.rejected", decision.decided_by, {"remaining_approvals_cancelled": True})
        elif pending == 0:
            db.execute(
                "UPDATE automation_runs SET status='queued',updated_at=? WHERE id=?", (now, run_id)
            )
            db.execute(
                "UPDATE automation_run_steps SET status='pending',updated_at=? "
                "WHERE run_id=? AND status IN ('blocked','awaiting_approval')",
                (now, run_id),
            )
            _audit(db, run_id, "run.approvals_satisfied", decision.decided_by, {})
        return _run_detail(db, run_id)




@router.post("/worker/{run_id}/cancel-ack")
def acknowledge_cancellation(
    run_id: str,
    payload: WorkerHeartbeat,
    worker_token: str | None = Header(default=None, alias="X-Realityx-Worker-Token"),
):
    _require_worker_token(worker_token)
    with _connect() as db:
        db.execute("BEGIN IMMEDIATE")
        run = _get_run_or_404(db, run_id)
        if run["status"] not in {"leased", "running"} or run["worker_id"] != payload.worker_id:
            raise HTTPException(status_code=409, detail="Run is not leased to this worker")
        if not run["cancel_requested_at"]:
            raise HTTPException(status_code=409, detail="No cancellation has been requested")
        now = datetime.now(timezone.utc)
        if not run["lease_expires_at"] or datetime.fromisoformat(run["lease_expires_at"]) <= now:
            raise HTTPException(status_code=409, detail="Worker lease has expired")
        if not run["lease_token_hash"] or not hmac.compare_digest(run["lease_token_hash"], _lease_hash(payload.lease_token)):
            raise HTTPException(status_code=403, detail="Invalid lease token")
        active = db.execute(
            "SELECT COUNT(*) AS count FROM automation_run_steps WHERE run_id=? AND status='running'",
            (run_id,),
        ).fetchone()["count"]
        if active:
            raise HTTPException(status_code=409, detail="Worker must report all active steps stopped before acknowledging cancellation")
        db.execute(
            "UPDATE automation_run_steps SET status='cancelled',updated_at=? WHERE run_id=? AND status IN ('pending','blocked','awaiting_approval')",
            (now.isoformat(), run_id),
        )
        db.execute(
            "UPDATE automation_runs SET status='cancelled',lease_token_hash=NULL,lease_expires_at=NULL,updated_at=? WHERE id=?",
            (now.isoformat(), run_id),
        )
        db.execute("UPDATE automation_approvals SET status='cancelled',decided_at=? WHERE run_id=? AND status='pending'", (now.isoformat(), run_id))
        _audit(db, run_id, "run.cancelled", payload.worker_id, {"acknowledged": True})
        return _run_detail(db, run_id)


@router.post("/{run_id}/cancel")
def cancel_run(run_id: str, actor: str = "local-user"):
    with _connect() as db:
        db.execute("BEGIN IMMEDIATE")
        run = _get_run_or_404(db, run_id)
        now = _now()
        if run["status"] in {"leased", "running"}:
            if run["cancel_requested_at"]:
                return _run_detail(db, run_id)
            db.execute(
                "UPDATE automation_runs SET cancel_requested_at=?,updated_at=? WHERE id=?",
                (now, now, run_id),
            )
            _audit(db, run_id, "run.cancel_requested", actor, {"worker_id": run["worker_id"]})
            return _run_detail(db, run_id)
        if run["status"] not in {"awaiting_approval", "queued"}:
            raise HTTPException(status_code=409, detail="Run is already terminal and cannot be cancelled")
        db.execute("UPDATE automation_runs SET status='cancelled',updated_at=? WHERE id=?", (now, run_id))
        db.execute(
            "UPDATE automation_run_steps SET status='cancelled',updated_at=? "
            "WHERE run_id=? AND status IN ('pending','blocked','awaiting_approval')",
            (now, run_id),
        )
        db.execute(
            "UPDATE automation_approvals SET status='cancelled',decided_by=?,decided_at=? "
            "WHERE run_id=? AND status='pending'", (actor, now, run_id)
        )
        _audit(db, run_id, "run.cancelled", actor, {})
        return _run_detail(db, run_id)
