"""Agent registry API and permission-boundary tests."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import agents
import automation
import runtime
import app as app_module


class AgentRegistryTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.old_app_db = app_module.DB
        self.old_agents_db = agents.DB_PATH
        self.old_automation_db = automation.DB_PATH
        self.old_runtime_db = runtime.DB_PATH
        self.db_path = Path(self.temp_dir.name) / "agents.sqlite3"
        app_module.DB = self.db_path
        agents.DB_PATH = self.db_path
        automation.DB_PATH = self.db_path
        runtime.DB_PATH = self.db_path
        self.client_context = TestClient(app_module.app)
        self.client = self.client_context.__enter__()

    def tearDown(self):
        self.client_context.__exit__(None, None, None)
        app_module.DB = self.old_app_db
        agents.DB_PATH = self.old_agents_db
        automation.DB_PATH = self.old_automation_db
        runtime.DB_PATH = self.old_runtime_db
        self.temp_dir.cleanup()

    def test_builtin_role_templates_are_seeded_and_inert(self):
        response = self.client.get("/v1/agents")
        self.assertEqual(response.status_code, 200)
        items = response.json()["items"]
        self.assertGreaterEqual(len(items), 10)
        self.assertTrue(all(item["status"] == "template" for item in items))
        self.assertTrue(all(item["tool_allowlist"] == [] for item in items))
        self.assertTrue(all(item["execution_ready"] is False for item in items))

    def test_mutations_fail_closed_without_admin_secret(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("REALITYX_ADMIN_TOKEN", None)
            response = self.client.post("/v1/agents", json={
                "id": "custom-helper", "name": "Custom", "role": "Testing"
            })
        self.assertEqual(response.status_code, 503)

    def test_create_requires_valid_admin_token(self):
        with patch.dict(os.environ, {"REALITYX_ADMIN_TOKEN": "test-secret"}):
            bad = self.client.post("/v1/agents", json={
                "id": "custom-helper", "name": "Custom", "role": "Testing"
            }, headers={"X-Realityx-Admin-Token": "wrong"})
            self.assertEqual(bad.status_code, 403)
            good = self.client.post("/v1/agents", json={
                "id": "custom-helper", "name": "Custom", "role": "Testing"
            }, headers={"X-Realityx-Admin-Token": "test-secret"})
        self.assertEqual(good.status_code, 201, good.text)
        self.assertEqual(good.json()["status"], "draft")

    def test_unknown_tools_are_rejected(self):
        with patch.dict(os.environ, {"REALITYX_ADMIN_TOKEN": "test-secret"}):
            response = self.client.post("/v1/agents", json={
                "id": "unsafe-helper", "name": "Unsafe", "role": "Testing",
                "tool_allowlist": ["shell.execute"]
            }, headers={"X-Realityx-Admin-Token": "test-secret"})
        self.assertEqual(response.status_code, 422)

    def test_agent_activation_is_explicit_and_template_cannot_activate_directly(self):
        with patch.dict(os.environ, {"REALITYX_ADMIN_TOKEN": "test-secret"}):
            template = self.client.put("/v1/agents/coordinator/status", json={"status": "active"},
                headers={"X-Realityx-Admin-Token": "test-secret"})
            self.assertEqual(template.status_code, 409)
            created = self.client.post("/v1/agents", json={
                "id": "custom-helper", "name": "Custom", "role": "Testing"
            }, headers={"X-Realityx-Admin-Token": "test-secret"})
            active = self.client.put("/v1/agents/custom-helper/status", json={"status": "active"},
                headers={"X-Realityx-Admin-Token": "test-secret"})
        self.assertEqual(active.status_code, 200)
        self.assertEqual(active.json()["status"], "active")
        self.assertFalse(active.json()["execution_ready"])

    def test_agent_mutations_are_audited_and_history_is_immutable(self):
        with patch.dict(os.environ, {"REALITYX_ADMIN_TOKEN": "test-secret"}):
            created = self.client.post("/v1/agents", json={
                "id": "audited-helper", "name": "Audited", "role": "Testing"
            }, headers={"X-Realityx-Admin-Token": "test-secret"})
            self.assertEqual(created.status_code, 201, created.text)
            activated = self.client.put("/v1/agents/audited-helper/status", json={"status": "active"},
                headers={"X-Realityx-Admin-Token": "test-secret"})
            self.assertEqual(activated.status_code, 200, activated.text)
        history = self.client.get("/v1/agents/audited-helper/audit")
        self.assertEqual(history.status_code, 200)
        events = history.json()["items"]
        self.assertEqual([event["event_type"] for event in events],
            ["agent.status_changed", "agent.created"])
        event_id = events[0]["id"]
        with self.assertRaises(Exception):
            with agents._connect() as db:
                db.execute("UPDATE agent_audit_events SET actor='tampered' WHERE id=?", (event_id,))
        with self.assertRaises(Exception):
            with agents._connect() as db:
                db.execute("DELETE FROM agent_audit_events WHERE id=?", (event_id,))

    def test_scenario_agent_assignment_requires_active_registry_entry(self):
        template_scenario = self.client.post("/v1/automation/scenarios", json={
            "name": "Template assignment",
            "steps": [{"id": "work", "title": "Work", "agent_id": "coordinator"}],
        })
        template_validation = self.client.post(
            f"/v1/automation/scenarios/{template_scenario.json()['id']}/validate"
        )
        self.assertFalse(template_validation.json()["valid"])
        self.assertIn("not active", " ".join(template_validation.json()["errors"]))

        with patch.dict(os.environ, {"REALITYX_ADMIN_TOKEN": "test-secret"}):
            created_agent = self.client.post("/v1/agents", json={
                "id": "runtime-helper", "name": "Runtime Helper", "role": "Testing"
            }, headers={"X-Realityx-Admin-Token": "test-secret"})
            self.assertEqual(created_agent.status_code, 201)
            activated = self.client.put("/v1/agents/runtime-helper/status", json={"status": "active"},
                headers={"X-Realityx-Admin-Token": "test-secret"})
            self.assertEqual(activated.status_code, 200)

        scenario = self.client.post("/v1/automation/scenarios", json={
            "name": "Assigned agent scenario",
            "steps": [{"id": "work", "title": "Work", "agent_id": "runtime-helper"}],
        })
        scenario_id = scenario.json()["id"]
        validation = self.client.post(f"/v1/automation/scenarios/{scenario_id}/validate")
        self.assertTrue(validation.json()["valid"], validation.text)

        with patch.dict(os.environ, {"REALITYX_ADMIN_TOKEN": "test-secret"}):
            disabled = self.client.put("/v1/agents/runtime-helper/status", json={"status": "disabled"},
                headers={"X-Realityx-Admin-Token": "test-secret"})
            self.assertEqual(disabled.status_code, 200)

        run = self.client.post("/v1/automation/runs", json={"scenario_id": scenario_id})
        self.assertEqual(run.status_code, 409)
        self.assertIn("no longer active", str(run.json()["detail"]))

    def test_duplicate_agent_id_returns_conflict(self):
        with patch.dict(os.environ, {"REALITYX_ADMIN_TOKEN": "test-secret"}):
            payload = {"id": "custom-helper", "name": "Custom", "role": "Testing"}
            first = self.client.post("/v1/agents", json=payload,
                headers={"X-Realityx-Admin-Token": "test-secret"})
            second = self.client.post("/v1/agents", json=payload,
                headers={"X-Realityx-Admin-Token": "test-secret"})
        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 409)

