import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
WORKFLOW = ROOT.parent.parent / ".github" / "workflows" / "multi-management-supervisor.yml"


class MaintenanceSupervisorTests(unittest.TestCase):
    def test_supervisor_is_scheduled_and_manual(self):
        source = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("schedule:", source)
        self.assertIn("workflow_dispatch:", source)
        self.assertIn('cron: "15 5 * * *"', source)

    def test_supervisor_is_read_only_and_does_not_receive_secrets(self):
        source = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("contents: read", source)
        self.assertIn("persist-credentials: false", source)
        self.assertNotIn("pull_request_target:", source)
        self.assertNotIn("secrets.", source)
        self.assertNotIn("contents: write", source)

    def test_supervisor_produces_a_report(self):
        source = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("maintenance-report.md", source)
        self.assertIn("actions/upload-artifact@", source)


if __name__ == "__main__":
    unittest.main()
