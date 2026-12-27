"""API tests for durable run, approval and audit control-plane behavior."""
import os
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fastapi.testclient import TestClient

import app as app_module
import automation
import runtime


class RuntimeApiTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "runtime-test.sqlite3"
        self.old_app_db = app_module.DB
        self.old_automation_db = automation.DB_PATH
        self.old_runtime_db = runtime.DB_PATH
        self.old_worker_token = os.environ.get("REALITYX_WORKER_TOKEN")
        os.environ.pop("REALITYX_WORKER_TOKEN", None)
        app_module.DB = self.db_path
        automation.DB_PATH = self.db_path
        runtime.DB_PATH = self.db_path
        self.client_context = TestClient(app_module.app)
        self.client = self.client_context.__enter__()

    def tearDown(self):
        self.client_context.__exit__(None, None, None)
        app_module.DB = self.old_app_db
        automation.DB_PATH = self.old_automation_db
        runtime.DB_PATH = self.old_runtime_db
        if self.old_worker_token is None:
            os.environ.pop("REALITYX_WORKER_TOKEN", None)
        else:
            os.environ["REALITYX_WORKER_TOKEN"] = self.old_worker_token
        self.temp_dir.cleanup()

    def create_validated(self, risk="low", approval="high_impact", kind="agent"):
        payload = {
            "name": "Run lifecycle test",
            "risk_level": risk,
            "approval_policy": approval,
            "steps": [{"id": "step-one", "title": "First step", "kind": kind}],
        }
        created = self.client.post("/v1/automation/scenarios", json=payload)
        self.assertEqual(created.status_code, 201, created.text)
        scenario_id = created.json()["id"]
        validated = self.client.post(f"/v1/automation/scenarios/{scenario_id}/validate")
        self.assertTrue(validated.json()["valid"])
        return scenario_id

    def test_run_requires_validated_scenario(self):
        created = self.client.post("/v1/automation/scenarios", json={
            "name": "Draft", "steps": [{"id": "one", "title": "One"}]
        })
        response = self.client.post("/v1/automation/runs", json={"scenario_id": created.json()["id"]})
        self.assertEqual(response.status_code, 409)

    def test_low_risk_run_is_queued_but_never_executed(self):
        scenario_id = self.create_validated()
        response = self.client.post("/v1/automation/runs", json={"scenario_id": scenario_id})
        self.assertEqual(response.status_code, 201, response.text)
        body = response.json()
        self.assertEqual(body["status"], "queued")
        self.assertEqual(body["steps"][0]["status"], "pending")
        self.assertTrue(any(event["event_type"] == "run.created" for event in body["audit"]))

    def test_high_risk_run_waits_for_human_approval(self):
        scenario_id = self.create_validated(risk="high")
        response = self.client.post("/v1/automation/runs", json={"scenario_id": scenario_id})
        self.assertEqual(response.status_code, 201, response.text)
        body = response.json()
        self.assertEqual(body["status"], "awaiting_approval")
        self.assertEqual(len(body["approvals"]), 1)
        approval = body["approvals"][0]
        decided = self.client.post(
            f"/v1/automation/runs/{body['id']}/approvals/{approval['id']}",
            json={"decision": "approved", "decided_by": "reviewer", "reason": "Reviewed"},
        )
        self.assertEqual(decided.status_code, 200, decided.text)
        self.assertEqual(decided.json()["status"], "queued")
        self.assertTrue(any(event["event_type"] == "approval.approved" for event in decided.json()["audit"]))

    def test_external_step_requires_approval_under_high_impact_policy(self):
        scenario_id = self.create_validated(kind="http")
        response = self.client.post("/v1/automation/runs", json={"scenario_id": scenario_id})
        self.assertEqual(response.status_code, 201, response.text)
        self.assertEqual(response.json()["status"], "awaiting_approval")
        self.assertEqual(response.json()["approvals"][0]["step_id"], "step-one")

    def test_idempotency_key_returns_same_run(self):
        scenario_id = self.create_validated()
        first = self.client.post(
            "/v1/automation/runs", json={"scenario_id": scenario_id},
            headers={"Idempotency-Key": "request-123"},
        )
        second = self.client.post(
            "/v1/automation/runs", json={"scenario_id": scenario_id},
            headers={"Idempotency-Key": "request-123"},
        )
        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 201)
        self.assertEqual(first.json()["id"], second.json()["id"])

    def test_rejected_approval_prevents_queueing(self):
        scenario_id = self.create_validated(risk="critical")
        created = self.client.post("/v1/automation/runs", json={"scenario_id": scenario_id}).json()
        approval = created["approvals"][0]
        response = self.client.post(
            f"/v1/automation/runs/{created['id']}/approvals/{approval['id']}",
            json={"decision": "rejected", "decided_by": "reviewer", "reason": "Unsafe"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "rejected")

    def test_rejection_closes_remaining_approval_requests(self):
        created = self.client.post("/v1/automation/scenarios", json={
            "name": "Two approvals",
            "approval_policy": "every_step",
            "steps": [
                {"id": "first", "title": "First"},
                {"id": "second", "title": "Second"},
            ],
        })
        scenario_id = created.json()["id"]
        self.client.post(f"/v1/automation/scenarios/{scenario_id}/validate")
        run = self.client.post("/v1/automation/runs", json={"scenario_id": scenario_id}).json()
        self.assertEqual(len(run["approvals"]), 2)
        first = run["approvals"][0]
        rejected = self.client.post(
            f"/v1/automation/runs/{run['id']}/approvals/{first['id']}",
            json={"decision": "rejected", "decided_by": "reviewer", "reason": "Denied"},
        )
        self.assertEqual(rejected.status_code, 200)
        self.assertEqual(rejected.json()["status"], "rejected")
        self.assertTrue(all(item["status"] != "pending" for item in rejected.json()["approvals"]))

    def test_audit_events_are_append_only(self):
        scenario_id = self.create_validated()
        created = self.client.post("/v1/automation/runs", json={"scenario_id": scenario_id}).json()
        event_id = created["audit"][0]["id"]
        with self.assertRaises(Exception):
            with runtime._connect() as db:
                db.execute("UPDATE automation_audit_events SET actor='tampered' WHERE id=?", (event_id,))
        with self.assertRaises(Exception):
            with runtime._connect() as db:
                db.execute("DELETE FROM automation_audit_events WHERE id=?", (event_id,))

    def test_cancel_before_execution(self):
        scenario_id = self.create_validated()
        created = self.client.post("/v1/automation/runs", json={"scenario_id": scenario_id}).json()
        cancelled = self.client.post(f"/v1/automation/runs/{created['id']}/cancel")
        self.assertEqual(cancelled.status_code, 200)
        self.assertEqual(cancelled.json()["status"], "cancelled")



    def test_worker_claim_fails_closed_without_configured_token(self):
        scenario_id = self.create_validated()
        self.client.post("/v1/automation/runs", json={"scenario_id": scenario_id})
        response = self.client.post("/v1/automation/runs/worker/claim", json={"worker_id": "worker-a"})
        self.assertEqual(response.status_code, 503)

    def test_worker_claim_rejects_invalid_token(self):
        os.environ["REALITYX_WORKER_TOKEN"] = "server-secret-token"
        response = self.client.post("/v1/automation/runs/worker/claim", json={"worker_id": "worker-a"}, headers={"X-Realityx-Worker-Token": "wrong"})
        self.assertEqual(response.status_code, 403)

    def test_worker_claim_leases_once_and_hides_hash(self):
        os.environ["REALITYX_WORKER_TOKEN"] = "server-secret-token"
        scenario_id = self.create_validated()
        created = self.client.post("/v1/automation/runs", json={"scenario_id": scenario_id}).json()
        headers = {"X-Realityx-Worker-Token": "server-secret-token"}
        first = self.client.post("/v1/automation/runs/worker/claim", json={"worker_id": "worker-a"}, headers=headers)
        self.assertEqual(first.status_code, 200, first.text)
        body = first.json()
        self.assertTrue(body["claimed"])
        self.assertEqual(body["run"]["status"], "leased")
        self.assertNotIn("lease_token_hash", body["run"])
        self.assertTrue(body["lease_token"])
        second = self.client.post("/v1/automation/runs/worker/claim", json={"worker_id": "worker-b"}, headers=headers)
        self.assertFalse(second.json()["claimed"])
        public = self.client.get(f"/v1/automation/runs/{created['id']}").json()
        self.assertNotIn("lease_token_hash", public)

    def test_worker_heartbeat_extends_lease_and_rejects_wrong_token(self):
        os.environ["REALITYX_WORKER_TOKEN"] = "server-secret-token"
        scenario_id = self.create_validated()
        created = self.client.post("/v1/automation/runs", json={"scenario_id": scenario_id}).json()
        headers = {"X-Realityx-Worker-Token": "server-secret-token"}
        claim = self.client.post("/v1/automation/runs/worker/claim", json={"worker_id": "worker-a", "lease_seconds": 60}, headers=headers).json()
        wrong = self.client.post(f"/v1/automation/runs/worker/{created['id']}/heartbeat", json={"worker_id": "worker-a", "lease_token": "x" * 40, "lease_seconds": 120}, headers=headers)
        self.assertEqual(wrong.status_code, 403)
        heartbeat = self.client.post(f"/v1/automation/runs/worker/{created['id']}/heartbeat", json={"worker_id": "worker-a", "lease_token": claim["lease_token"], "lease_seconds": 180}, headers=headers)
        self.assertEqual(heartbeat.status_code, 200, heartbeat.text)
        self.assertEqual(heartbeat.json()["status"], "leased")
        self.assertNotEqual(heartbeat.json()["lease_expires_at"], claim["lease_expires_at"])



    def test_worker_step_reporting_enforces_dependencies_and_finishes_run(self):
        os.environ["REALITYX_WORKER_TOKEN"] = "server-secret-token"
        created = self.client.post("/v1/automation/scenarios", json={
            "name": "Two step execution report",
            "steps": [
                {"id": "first", "title": "First"},
                {"id": "second", "title": "Second", "depends_on": ["first"]},
            ],
        }).json()
        scenario_id = created["id"]
        self.client.post(f"/v1/automation/scenarios/{scenario_id}/validate")
        run = self.client.post("/v1/automation/runs", json={"scenario_id": scenario_id}).json()
        headers = {"X-Realityx-Worker-Token": "server-secret-token"}
        claim = self.client.post("/v1/automation/runs/worker/claim", json={"worker_id": "worker-a"}, headers=headers).json()
        lease = {"worker_id": "worker-a", "lease_token": claim["lease_token"]}
        second_start = self.client.post(
            f"/v1/automation/runs/worker/{run['id']}/steps/second/report",
            json={**lease, "status": "running"}, headers=headers,
        )
        self.assertEqual(second_start.status_code, 409)
        first_start = self.client.post(
            f"/v1/automation/runs/worker/{run['id']}/steps/first/report",
            json={**lease, "status": "running"}, headers=headers,
        )
        self.assertEqual(first_start.status_code, 200, first_start.text)
        first_done = self.client.post(
            f"/v1/automation/runs/worker/{run['id']}/steps/first/report",
            json={**lease, "status": "succeeded", "output": {"ok": True}}, headers=headers,
        )
        self.assertEqual(first_done.status_code, 200, first_done.text)
        second_start = self.client.post(
            f"/v1/automation/runs/worker/{run['id']}/steps/second/report",
            json={**lease, "status": "running"}, headers=headers,
        )
        self.assertEqual(second_start.status_code, 200, second_start.text)
        second_done = self.client.post(
            f"/v1/automation/runs/worker/{run['id']}/steps/second/report",
            json={**lease, "status": "succeeded", "output": {"complete": True}}, headers=headers,
        )
        self.assertEqual(second_done.status_code, 200, second_done.text)
        self.assertEqual(second_done.json()["status"], "succeeded")


    def test_running_run_cancellation_is_cooperative_and_requires_worker_ack(self):
        os.environ["REALITYX_WORKER_TOKEN"] = "server-secret-token"
        scenario = self.client.post("/v1/automation/scenarios", json={
            "name": "Cancelable",
            "steps": [{"id": "only", "title": "Only step"}],
        }).json()
        self.client.post(f"/v1/automation/scenarios/{scenario['id']}/validate")
        run = self.client.post("/v1/automation/runs", json={"scenario_id": scenario["id"]}).json()
        headers = {"X-Realityx-Worker-Token": "server-secret-token"}
        claim = self.client.post("/v1/automation/runs/worker/claim", json={"worker_id": "worker-a"}, headers=headers).json()
        lease = {"worker_id": "worker-a", "lease_token": claim["lease_token"]}
        started = self.client.post(
            f"/v1/automation/runs/worker/{run['id']}/steps/only/report",
            json={**lease, "status": "running"}, headers=headers,
        )
        self.assertEqual(started.status_code, 200, started.text)
        requested = self.client.post(f"/v1/automation/runs/{run['id']}/cancel")
        self.assertEqual(requested.status_code, 200)
        self.assertEqual(requested.json()["status"], "running")
        self.assertTrue(requested.json()["cancel_requested_at"])
        heartbeat = self.client.post(
            f"/v1/automation/runs/worker/{run['id']}/heartbeat",
            json={**lease, "lease_seconds": 120}, headers=headers,
        )
        self.assertTrue(heartbeat.json()["cancel_requested"])
        premature_ack = self.client.post(
            f"/v1/automation/runs/worker/{run['id']}/cancel-ack",
            json=lease, headers=headers,
        )
        self.assertEqual(premature_ack.status_code, 409)
        finished = self.client.post(
            f"/v1/automation/runs/worker/{run['id']}/steps/only/report",
            json={**lease, "status": "succeeded"}, headers=headers,
        )
        self.assertEqual(finished.status_code, 200, finished.text)
        self.assertEqual(finished.json()["status"], "cancelled")

    def test_worker_can_acknowledge_cancellation_when_no_step_is_active(self):
        os.environ["REALITYX_WORKER_TOKEN"] = "server-secret-token"
        scenario_id = self.create_validated()
        run = self.client.post("/v1/automation/runs", json={"scenario_id": scenario_id}).json()
        headers = {"X-Realityx-Worker-Token": "server-secret-token"}
        claim = self.client.post("/v1/automation/runs/worker/claim", json={"worker_id": "worker-a"}, headers=headers).json()
        lease = {"worker_id": "worker-a", "lease_token": claim["lease_token"]}
        requested = self.client.post(f"/v1/automation/runs/{run['id']}/cancel")
        self.assertEqual(requested.status_code, 200)
        ack = self.client.post(
            f"/v1/automation/runs/worker/{run['id']}/cancel-ack",
            json=lease, headers=headers,
        )
        self.assertEqual(ack.status_code, 200, ack.text)
        self.assertEqual(ack.json()["status"], "cancelled")
        self.assertNotIn("lease_token_hash", ack.json())


    def test_concurrent_workers_cannot_claim_the_same_run(self):
        os.environ["REALITYX_WORKER_TOKEN"] = "server-secret-token"
        scenario_id = self.create_validated()
        self.client.post("/v1/automation/runs", json={"scenario_id": scenario_id})
        headers = {"X-Realityx-Worker-Token": "server-secret-token"}
        def claim(worker):
            return self.client.post(
                "/v1/automation/runs/worker/claim",
                json={"worker_id": worker},
                headers=headers,
            )
        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(claim, ["worker-a", "worker-b"]))
        bodies = [response.json() for response in responses]
        self.assertEqual(sum(1 for body in bodies if body["claimed"]), 1)
        self.assertEqual(sum(1 for body in bodies if not body["claimed"]), 1)

    def test_expired_worker_lease_is_not_silently_requeued(self):
        os.environ["REALITYX_WORKER_TOKEN"] = "server-secret-token"
        scenario_id = self.create_validated()
        run = self.client.post("/v1/automation/runs", json={"scenario_id": scenario_id}).json()
        headers = {"X-Realityx-Worker-Token": "server-secret-token"}
        claim = self.client.post(
            "/v1/automation/runs/worker/claim",
            json={"worker_id": "worker-a"},
            headers=headers,
        ).json()
        with runtime._connect() as db:
            db.execute(
                "UPDATE automation_runs SET lease_expires_at=? WHERE id=?",
                ("2000-01-01T00:00:00+00:00", run["id"]),
            )
        heartbeat = self.client.post(
            f"/v1/automation/runs/worker/{run['id']}/heartbeat",
            json={"worker_id": "worker-a", "lease_token": claim["lease_token"]},
            headers=headers,
        )
        self.assertEqual(heartbeat.status_code, 409)
        next_claim = self.client.post(
            "/v1/automation/runs/worker/claim",
            json={"worker_id": "worker-b"},
            headers=headers,
        )
        self.assertFalse(next_claim.json()["claimed"])
        self.assertEqual(self.client.get(f"/v1/automation/runs/{run['id']}").json()["status"], "leased")


    def test_existing_run_database_migrates_worker_and_cancellation_columns(self):
        legacy_path = Path(self.temp_dir.name) / "legacy.sqlite3"
        previous_path = runtime.DB_PATH
        runtime.DB_PATH = legacy_path
        try:
            with sqlite3.connect(legacy_path) as db:
                db.execute("""
                    CREATE TABLE automation_runs (
                        id TEXT PRIMARY KEY,
                        scenario_id TEXT NOT NULL,
                        scenario_version INTEGER NOT NULL,
                        status TEXT NOT NULL,
                        input_json TEXT NOT NULL,
                        idempotency_key TEXT UNIQUE,
                        requested_by TEXT NOT NULL,
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL,
                        error TEXT
                    )
                """)
            runtime.init_run_store()
            with runtime._connect() as db:
                columns = {row["name"] for row in db.execute("PRAGMA table_info(automation_runs)")}
            self.assertTrue({"worker_id", "lease_token_hash", "lease_expires_at", "cancel_requested_at"}.issubset(columns))
        finally:
            runtime.DB_PATH = previous_path


if __name__ == "__main__":
    unittest.main()
