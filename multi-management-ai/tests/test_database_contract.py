import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


class DatabaseContractTests(unittest.TestCase):
    def test_core_tables_exist(self):
        sql = (ROOT / "database" / "001_init.sql").read_text(encoding="utf-8")
        for table in (
            "app_users", "conversations", "conversation_messages",
            "learning_courses", "learning_lessons", "learning_progress",
            "learning_attempts", "agent_tasks", "management_decisions",
            "audit_events", "kpi_snapshots",
        ):
            self.assertRegex(sql, rf"CREATE TABLE IF NOT EXISTS {table}\b")

    def test_curriculum_has_24_lessons(self):
        sql = (ROOT / "database" / "002_professor_max_curriculum.sql").read_text(encoding="utf-8")
        lesson_numbers = [int(n) for n in re.findall(r"\n\((\d+),'", sql)]
        self.assertEqual(lesson_numbers, list(range(1, 25)))

    def test_learning_completion_uses_actual_curriculum_length(self):
        source = (ROOT / "backend" / "app" / "main.py").read_text(encoding="utf-8")
        self.assertIn("MAX(all_lessons.lesson_number)", source)
        self.assertIn("lesson[2]", source)

    def test_backend_exposes_learning_persistence(self):
        source = (ROOT / "backend" / "app" / "main.py").read_text(encoding="utf-8")
        for route in (
            '/v1/learning/courses',
            '/v1/learning/courses/{course_key}/lessons',
            '/v1/learning/attempts',
            '/v1/learning/progress/{user_id}',
        ):
            self.assertIn(route, source)
        self.assertIn("INTERNAL_API_TOKEN", source)


if __name__ == "__main__":
    unittest.main()
