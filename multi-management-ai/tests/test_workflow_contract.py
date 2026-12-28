import json
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / "workflows"


class WorkflowContractTests(unittest.TestCase):
    def load(self, filename):
        with (WORKFLOWS / filename).open(encoding="utf-8") as handle:
            return json.load(handle)

    def assert_workflow_graph(self, workflow):
        self.assertTrue(workflow.get("name"))
        nodes = workflow.get("nodes", [])
        names = {node["name"] for node in nodes}
        self.assertEqual(len(names), len(nodes), "node names must be unique")
        is_error_workflow = any(node["type"] == "n8n-nodes-base.errorTrigger" for node in nodes)
        if is_error_workflow:
            self.assertGreaterEqual(len(nodes), 2)
        else:
            self.assertGreaterEqual(len(nodes), 4)
            self.assertTrue(any(node["type"] == "n8n-nodes-base.webhook" for node in nodes))
            self.assertTrue(any(node["type"] == "n8n-nodes-base.respondToWebhook" for node in nodes))
        for source, outputs in workflow.get("connections", {}).items():
            self.assertIn(source, names, f"unknown connection source: {source}")
            for channel in outputs.values():
                for branch in channel:
                    for edge in branch:
                        self.assertIn(edge["node"], names, f"unknown connection target: {edge['node']}")
        serialized = json.dumps(workflow)
        self.assertNotIn("gsk_", serialized, "real Groq keys must never be committed")
        self.assertNotIn("Bearer ey", serialized, "real bearer tokens must never be committed")

    def test_professor_max_workflow(self):
        workflow = self.load("professor-max-v1.json")
        self.assert_workflow_graph(workflow)
        names = {n["name"] for n in workflow["nodes"]}
        self.assertIn("Ask Professor Max (Groq)", names)
        self.assertIn("Load Course Lessons", names)
        self.assertIn("Persist User Message", names)
        self.assertIn("Persist Assistant Message", names)
        self.assertIn("Is Evaluation?", names)
        self.assertIn("Save Learning Attempt and Progress", names)
        self.assertIn("/v1/learning/attempts", json.dumps(workflow))

    def test_professor_evaluation_is_persisted(self):
        workflow = self.load("professor-max-v1.json")
        self.assertIn("Save Learning Attempt and Progress", {n["name"] for n in workflow["nodes"]})
        self.assertIn("conversation_id", json.dumps(workflow))
        self.assertIn("evaluation", json.dumps(workflow))

    def test_global_error_handler(self):
        workflow = self.load("global-error-handler-v1.json")
        self.assert_workflow_graph(workflow)
        self.assertIn("Normalize Safe Error Details", {n["name"] for n in workflow["nodes"]})
        self.assertIn("Write Error to Audit Log", {n["name"] for n in workflow["nodes"]})

    def test_ceo_multi_agent_workflow(self):
        workflow = self.load("ceo-multi-agent-v1.json")
        self.assert_workflow_graph(workflow)
        self.assertIn("Run Specialist Agents", {n["name"] for n in workflow["nodes"]})
        names = {n["name"] for n in workflow["nodes"]}
        self.assertIn("CEO Final Synthesis", names)
        self.assertIn("Record CEO Task", names)
        self.assertIn("Persist CEO Task Result", names)


if __name__ == "__main__":
    unittest.main()
