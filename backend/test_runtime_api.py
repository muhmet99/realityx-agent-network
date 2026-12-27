"""API tests for durable run, approval and audit control-plane behavior."""
import tempfile
import unittest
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


if __name__ == "__main__":
    unittest.main()
