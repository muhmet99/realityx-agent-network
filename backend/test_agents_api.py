"""Agent registry API and permission-boundary tests."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import agents
import app as app_module


class AgentRegistryTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.old_app_db = app_module.DB
        self.old_agents_db = agents.DB_PATH
        self.db_path = Path(self.temp_dir.name) / "agents.sqlite3"
        app_module.DB = self.db_path
        agents.DB_PATH = self.db_path
        self.client_context = TestClient(app_module.app)
        self.client = self.client_context.__enter__()

    def tearDown(self):
        self.client_context.__exit__(None, None, None)
        app_module.DB = self.old_app_db
        agents.DB_PATH = self.old_agents_db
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

    def test_duplicate_agent_id_returns_conflict(self):
        with patch.dict(os.environ, {"REALITYX_ADMIN_TOKEN": "test-secret"}):
            payload = {"id": "custom-helper", "name": "Custom", "role": "Testing"}
            first = self.client.post("/v1/agents", json=payload,
                headers={"X-Realityx-Admin-Token": "test-secret"})
            second = self.client.post("/v1/agents", json=payload,
                headers={"X-Realityx-Admin-Token": "test-secret"})
        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 409)


if __typeof_text__ === "undefined") {}
