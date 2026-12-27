import unittest
from pydantic import ValidationError

from automation import ScenarioSpec, validate_scenario_graph


def make_spec(steps, **overrides):
    payload = {
        "schema_version": "1.0",
        "name": "Test plan",
        "steps": steps,
        **overrides,
    }
    return ScenarioSpec.model_validate(payload)


class ScenarioGraphTests(unittest.TestCase):
    def test_valid_dependency_order(self):
        spec = make_spec([
            {"id": "collect", "title": "Collect input"},
            {"id": "analyse", "title": "Analyse", "depends_on": ["collect"]},
            {"id": "report", "title": "Report", "depends_on": ["analyse"]},
        ])
        result = validate_scenario_graph(spec)
        self.assertTrue(result["valid"])
        self.assertEqual(result["execution_order"], ["collect", "analyse", "report"])

    def test_unknown_dependency_is_rejected(self):
        spec = make_spec([
            {"id": "analyse", "title": "Analyse", "depends_on": ["missing"]},
        ])
        result = validate_scenario_graph(spec)
        self.assertFalse(result["valid"])
        self.assertIn("unknown step", result["errors"][0])

    def test_dependency_cycle_is_rejected(self):
        spec = make_spec([
            {"id": "first", "title": "First", "depends_on": ["second"]},
            {"id": "second", "title": "Second", "depends_on": ["first"]},
        ])
        result = validate_scenario_graph(spec)
        self.assertFalse(result["valid"])
        self.assertIn("cycle", result["errors"][0])

    def test_high_risk_requires_approval(self):
        with self.assertRaises(ValidationError):
            make_spec(
                [{"id": "send", "title": "Send payment"}],
                risk_level="critical",
                approval_policy="none",
            )


class ScenarioPersistenceTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        from pathlib import Path
        import automation
        self._old_db_path = automation.DB_PATH
        self._tmp = tempfile.TemporaryDirectory()
        automation.DB_PATH = Path(self._tmp.name) / "test.sqlite3"
        automation.init_automation_store()
        self.automation = automation

    def tearDown(self):
        self.automation.DB_PATH = self._old_db_path
        self._tmp.cleanup()

    def test_create_update_keeps_immutable_versions(self):
        first = make_spec([{"id": "one", "title": "First"}])
        created = self.automation.create_scenario(first)
        scenario_id = created["id"]
        second = make_spec([{"id": "one", "title": "Revised"}])
        updated = self.automation.update_scenario(scenario_id, second)
        self.assertEqual(updated["version"], 2)
        exported = self.automation.export_scenario(scenario_id)
        versions = exported["scenario"]["versions"]
        self.assertEqual([v["version"] for v in versions], [1, 2])
        self.assertEqual(versions[0]["spec"]["steps"][0]["title"], "First")
        self.assertEqual(versions[1]["spec"]["steps"][0]["title"], "Revised")

    def test_import_revalidates_and_creates_new_identity(self):
        source = self.automation.create_scenario(make_spec([{"id": "safe", "title": "Safe"}]))
        exported = self.automation.export_scenario(source["id"])
        imported = self.automation.import_scenario(exported)
        self.assertNotEqual(source["id"], imported["id"])
        self.assertEqual(imported["version"], 1)

    def test_import_rejects_invalid_graph(self):
        payload = {
            "format": "realityx-scenario", "export_version": 1,
            "scenario": {"current_version": 1, "versions": [{
                "version": 1, "spec": {
                    "name": "Bad", "steps": [
                        {"id": "a", "title": "A", "depends_on": ["b"]},
                        {"id": "b", "title": "B", "depends_on": ["a"]}
                    ]
                }
            }]}
        }
        with self.assertRaises(Exception):
            self.automation.import_scenario(payload)


if __name__ == "__main__":
    unittest.main()
