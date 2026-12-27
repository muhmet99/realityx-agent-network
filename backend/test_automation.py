import unittest

from automation import ScenarioSpec, validate_scenario_graph


def make_spec(steps):
    return ScenarioSpec.model_validate({
        "schema_version": "1.0",
        "name": "Test plan",
        "steps": steps,
    })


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


if __name__ == "__main__":
    unittest.main()
