"""Versioned, provider-neutral automation scenario definitions.

This module stores plans only. It deliberately does not execute generated code or
invoke n8n; execution is added after validation and authorization contracts exist.
"""
import json
import os
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator


DATA_DIR = Path(os.getenv("REALITYX_DATA_DIR", str(Path(__file__).resolve().parent.parent / "data")))
DATA_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA_DIR / "realityx.sqlite3"
router = APIRouter(prefix="/v1/automation/scenarios", tags=["automation-scenarios"])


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


def init_automation_store() -> None:
    with _connect() as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS automation_scenarios (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                description TEXT NOT NULL,
                status TEXT NOT NULL,
                current_version INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS automation_scenario_versions (
                scenario_id TEXT NOT NULL,
                version INTEGER NOT NULL,
                spec_json TEXT NOT NULL,
                validation_json TEXT,
                created_at TEXT NOT NULL,
                PRIMARY KEY (scenario_id, version),
                FOREIGN KEY (scenario_id) REFERENCES automation_scenarios(id) ON DELETE CASCADE
            )
        """)


class ScenarioStep(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=80, pattern=r"^[a-zA-Z0-9][a-zA-Z0-9._-]*$")
    title: str = Field(min_length=1, max_length=200)
    kind: Literal["agent", "http", "transform", "approval", "wait", "notification"] = "agent"
    depends_on: list[str] = Field(default_factory=list, max_length=100)
    agent_id: str | None = Field(default=None, max_length=120)
    tool_id: str | None = Field(default=None, max_length=120)
    config: dict = Field(default_factory=dict)
    timeout_seconds: int = Field(default=60, ge=1, le=3600)
    retries: int = Field(default=0, ge=0, le=5)


class ScenarioBudget(BaseModel):
    model_config = ConfigDict(extra="forbid")

    time_limit_seconds: int = Field(default=900, ge=1, le=86400)
    max_model_calls: int = Field(default=20, ge=1, le=1000)
    max_external_actions: int = Field(default=0, ge=0, le=100)


class ScenarioSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["1.0"] = "1.0"
    name: str = Field(min_length=1, max_length=160)
    description: str = Field(default="", max_length=4000)
    input_schema: dict = Field(default_factory=dict)
    output_schema: dict = Field(default_factory=dict)
    constraints: list[str] = Field(default_factory=list, max_length=100)
    steps: list[ScenarioStep] = Field(min_length=1, max_length=100)
    risk_level: Literal["low", "medium", "high", "critical"] = "low"
    approval_policy: Literal["none", "high_impact", "every_step"] = "high_impact"
    budgets: ScenarioBudget = Field(default_factory=ScenarioBudget)
    acceptance_criteria: list[str] = Field(default_factory=list, max_length=100)
    failure_policy: Literal["stop", "continue"] = "stop"

    @model_validator(mode="after")
    def require_approval_for_high_risk(self):
        if self.risk_level in {"high", "critical"} and self.approval_policy == "none":
            raise ValueError("High and critical risk scenarios must require human approval.")
        return self


def validate_scenario_graph(spec: ScenarioSpec) -> dict:
    errors: list[str] = []
    steps_by_id = {step.id: step for step in spec.steps}
    if len(steps_by_id) != len(spec.steps):
        errors.append("Step IDs must be unique.")

    for step in spec.steps:
        for dependency in step.depends_on:
            if dependency not in steps_by_id:
                errors.append(f"Step '{step.id}' depends on unknown step '{dependency}'.")
            elif dependency == step.id:
                errors.append(f"Step '{step.id}' cannot depend on itself.")

    if errors:
        return {"valid": False, "errors": errors, "execution_order": []}

    incoming = {step.id: set(step.depends_on) for step in spec.steps}
    order: list[str] = []
    ready = [step.id for step in spec.steps if not incoming[step.id]]
    while ready:
        current = ready.pop(0)
        order.append(current)
        for candidate in spec.steps:
            if current in incoming[candidate.id]:
                incoming[candidate.id].remove(current)
                if not incoming[candidate.id] and candidate.id not in order and candidate.id not in ready:
                    ready.append(candidate.id)

    if len(order) != len(spec.steps):
        return {"valid": False, "errors": ["Dependency cycle detected."], "execution_order": []}
    return {"valid": True, "errors": [], "execution_order": order}


def validate_agent_references(spec: ScenarioSpec) -> list[str]:
    """Require every explicitly assigned agent to exist and be active."""
    references = [step.agent_id for step in spec.steps if step.agent_id]
    if not references:
        return []
    unique_ids = sorted(set(references))
    placeholders = ",".join("?" for _ in unique_ids)
    try:
        with _connect() as db:
            rows = db.execute(
                f"SELECT id,status FROM agents WHERE id IN ({placeholders})",
                unique_ids,
            ).fetchall()
    except sqlite3.OperationalError:
        return ["Agent registry is not initialized."]
    states = {row["id"]: row["status"] for row in rows}
    errors = []
    for agent_id in unique_ids:
        if agent_id not in states:
            errors.append(f"Assigned agent '{agent_id}' does not exist.")
        elif states[agent_id] != "active":
            errors.append(f"Assigned agent '{agent_id}' is not active (status: {states[agent_id]}).")
    return errors


def _scenario_row(scenario_id: str):
    with _connect() as db:
        row = db.execute(
            "SELECT * FROM automation_scenarios WHERE id = ?", (scenario_id,)
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Scenario not found")
    return dict(row)


@router.post("", status_code=201)
def create_scenario(spec: ScenarioSpec):
    scenario_id = str(uuid.uuid4())
    now = _now()
    payload = spec.model_dump(mode="json")
    with _connect() as db:
        db.execute(
            "INSERT INTO automation_scenarios VALUES (?, ?, ?, ?, ?, ?, ?)",
            (scenario_id, spec.name, spec.description, "draft", 1, now, now),
        )
        db.execute(
            "INSERT INTO automation_scenario_versions VALUES (?, ?, ?, ?, ?)",
            (scenario_id, 1, json.dumps(payload, ensure_ascii=False), None, now),
        )
    return {"id": scenario_id, "version": 1, "status": "draft", "spec": payload}


@router.get("")
def list_scenarios():
    with _connect() as db:
        rows = db.execute(
            "SELECT id, name, description, status, current_version, created_at, updated_at "
            "FROM automation_scenarios ORDER BY updated_at DESC"
        ).fetchall()
    return {"items": [dict(row) for row in rows]}


@router.get("/{scenario_id}")
def get_scenario(scenario_id: str):
    row = _scenario_row(scenario_id)
    with _connect() as db:
        version = db.execute(
            "SELECT spec_json, validation_json, created_at FROM automation_scenario_versions "
            "WHERE scenario_id = ? AND version = ?",
            (scenario_id, row["current_version"]),
        ).fetchone()
    return {
        **row,
        "spec": json.loads(version["spec_json"]),
        "validation": json.loads(version["validation_json"]) if version["validation_json"] else None,
    }


@router.put("/{scenario_id}")
def update_scenario(scenario_id: str, spec: ScenarioSpec):
    row = _scenario_row(scenario_id)
    next_version = row["current_version"] + 1
    now = _now()
    payload = spec.model_dump(mode="json")
    with _connect() as db:
        db.execute(
            "UPDATE automation_scenarios SET name = ?, description = ?, status = 'draft', "
            "current_version = ?, updated_at = ? WHERE id = ?",
            (spec.name, spec.description, next_version, now, scenario_id),
        )
        db.execute(
            "INSERT INTO automation_scenario_versions VALUES (?, ?, ?, ?, ?)",
            (scenario_id, next_version, json.dumps(payload, ensure_ascii=False), None, now),
        )
    return {"id": scenario_id, "version": next_version, "status": "draft", "spec": payload}


@router.post("/{scenario_id}/validate")
def validate_scenario(scenario_id: str):
    row = _scenario_row(scenario_id)
    with _connect() as db:
        version = db.execute(
            "SELECT spec_json FROM automation_scenario_versions WHERE scenario_id = ? AND version = ?",
            (scenario_id, row["current_version"]),
        ).fetchone()
        spec = ScenarioSpec.model_validate(json.loads(version["spec_json"]))
        result = validate_scenario_graph(spec)
        if result["valid"]:
            agent_errors = validate_agent_references(spec)
            if agent_errors:
                result["valid"] = False
                result["errors"].extend(agent_errors)
        db.execute(
            "UPDATE automation_scenario_versions SET validation_json = ? "
            "WHERE scenario_id = ? AND version = ?",
            (json.dumps(result, ensure_ascii=False), scenario_id, row["current_version"]),
        )
        db.execute(
            "UPDATE automation_scenarios SET status = ?, updated_at = ? WHERE id = ?",
            ("validated" if result["valid"] else "draft", _now(), scenario_id),
        )
    return {"id": scenario_id, "version": row["current_version"], **result}


@router.get("/{scenario_id}/export")
def export_scenario(scenario_id: str):
    row = _scenario_row(scenario_id)
    with _connect() as db:
        versions = db.execute(
            "SELECT version, spec_json, validation_json, created_at "
            "FROM automation_scenario_versions WHERE scenario_id = ? ORDER BY version",
            (scenario_id,),
        ).fetchall()
    return {
        "format": "realityx-scenario",
        "export_version": 1,
        "scenario": {
            "id": scenario_id,
            "name": row["name"],
            "description": row["description"],
            "status": row["status"],
            "current_version": row["current_version"],
            "versions": [
                {
                    "version": item["version"],
                    "spec": json.loads(item["spec_json"]),
                    "validation": json.loads(item["validation_json"]) if item["validation_json"] else None,
                    "created_at": item["created_at"],
                }
                for item in versions
            ],
        },
    }


@router.post("/import", status_code=201)
def import_scenario(payload: dict):
    """Import only a validated current scenario definition; never import runtime state."""
    if payload.get("format") != "realityx-scenario" or payload.get("export_version") != 1:
        raise HTTPException(status_code=422, detail="Unsupported scenario export format")
    exported = payload.get("scenario")
    if not isinstance(exported, dict):
        raise HTTPException(status_code=422, detail="Missing scenario export")
    versions = exported.get("versions")
    current_version = exported.get("current_version")
    if not isinstance(versions, list) or not isinstance(current_version, int) or current_version < 1:
        raise HTTPException(status_code=422, detail="Invalid scenario version history")
    matches = [item for item in versions if isinstance(item, dict) and item.get("version") == current_version]
    if len(matches) != 1 or not isinstance(matches[0].get("spec"), dict):
        raise HTTPException(status_code=422, detail="Current scenario version is missing or ambiguous")
    try:
        spec = ScenarioSpec.model_validate(matches[0]["spec"])
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Invalid scenario specification: {exc}") from exc
    graph = validate_scenario_graph(spec)
    if not graph["valid"]:
        raise HTTPException(status_code=422, detail={"message": "Scenario graph is invalid", **graph})
    # Imported IDs, statuses, validation claims and historical versions are intentionally ignored.
    return create_scenario(spec)
