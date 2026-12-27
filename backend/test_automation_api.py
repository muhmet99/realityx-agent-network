"""HTTP-level tests for the generic automation scenario API."""
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

import app as app_module
import automation


class AutomationApiTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "api-test.sqlite3"
        self.old_app_db = app_module.DB
        self.old_automation_db = automation.DB_PATH
        app_module.DB = self.db_path
        automation.DB_PATH = self.db_path
        self.client_context = TestClient(app_module.app)
        self.client = self.client_context.__enter__()

    def tearDown(self):
        self.client_context.__exit__(None, None, None)
        app_module.DB = self.old_app_db
        automation.DB_PATH = self.old_automation_db
        self.temp_dir.cleanup()

    def payload(self):
        return {
            "name": "API test scenario",
            "description": "A safe test",
            "steps": [
                {"id": "collect", "title": "Collect"},
                {"id": "report", "title": "Report", "depends_on": ["collect"]},
            ],
        }

    def test_create_validate_and_get_scenario(self):
        response = self.client.post("/v1/automation/scenarios", json=self.payload())
        self.assertEqual(response.status_code, 201, response.text)
        scenario_id = response.json()["id"]

        validation = self.client.post(f"/v1/automation/scenarios/{scenario_id}/validate")
        self.assertEqual(validation.status_code, 200, validation.text)
        self.assertTrue(validation.json()["valid"])

        detail = self.client.get(f"/v1/automation/scenarios/{scenario_id}")
        self.assertEqual(detail.status_code, 200, detail.text)
        self.assertEqual(detail.json()["status"], "validated")

    def test_import_rejects_untrusted_or_invalid_payload(self):
        response = self.client.post("/v1/automation/scenarios/import", json={
            "format": "not-realityx", "export_version": 1, "scenario": {}
        })
        self.assertEqual(response.status_code, 422)

    def test_import_creates_new_scenario(self):
        created = self.client.post("/v1/automation/scenarios", json=self.payload())
        scenario_id = created.json()["id"]
        exported = self.client.get(f"/v1/automation/scenarios/{scenario_id}/export")
        self.assertEqual(exported.status_code, 200)
        imported = self.client.post("/v1/automation/scenarios/import", json=exported.json())
        self.assertEqual(imported.status_code, 201, imported.text)
        self.assertNotEqual(imported.json()["id"], scenario_id)


if __name__ == "__main__":
    unittest.main()
