"""Custom non-PC purpose and discovery tests; no network or real user data."""

import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from test_context import core, Store
from context_foundry.cli import parser, run


def custom_template():
    return {
        "schema_version": 1, "id": "study", "version": "1", "title": "Synthetic study",
        "fields": {
            "language": {"label": "Language", "type": "string", "question": "Which language?",
                         "why": "Choose materials", "depends_on": []},
            "level": {"label": "Level", "type": "string", "question": "What level?",
                      "why": "Choose difficulty", "depends_on": ["language"]},
            "minutes": {"label": "Minutes", "type": "integer", "question": "How much time?",
                        "why": "Set pace", "depends_on": [], "minimum": 1, "kinds": ["preference"]},
        },
        "tasks": {"plan": {"label": "Make a plan", "required": ["language", "level"],
                           "optional": ["minutes"]}},
    }


class CustomGoalTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.store = Store(self.root / "store")
        self.path = self.root / "template.json"
        self.path.write_text(json.dumps(custom_template()), encoding="utf-8")
        no_network = mock.patch("context_foundry.github_sync.GitHub", side_effect=AssertionError("network"))
        no_network.start()
        self.addCleanup(no_network.stop)

    def cli(self, *args):
        return run(parser().parse_args(["--store", str(self.store.root), "--profile", "study", *args]))

    def init(self, *args):
        return self.cli("init", "--label", "Synthetic study", "--template", str(self.path), *args)

    def test_single_goal_from_validation_to_reuse_and_change(self):
        self.assertEqual(self.cli("template", "--file", str(self.path))["id"], "study")
        self.assertFalse(self.store.root.exists())
        result = self.init()
        self.assertEqual(result["tasks"][0]["id"], "plan")
        self.assertEqual(result["questions"]["questions"][0]["field"], "language")
        self.path.unlink()  # profile retains its own validated template
        self.cli("set", "language", "--text", "English", "--source", "Synthetic answer")
        self.cli("set", "level", "--text", "Intermediate", "--source", "Synthetic answer")
        self.cli("set", "minutes", "--value", "20", "--kind", "preference", "--source", "Synthetic priority")
        result = self.cli("context")
        self.assertTrue(result["ready"])
        self.assertEqual(result["task"], "plan")
        self.assertEqual(self.cli("tasks")["tasks"], [{"id": "plan", "label": "Make a plan"}])
        discovered = self.cli("profiles")["profiles"][0]
        self.assertEqual(discovered["template_id"], "study")
        self.assertEqual(discovered["template_title"], "Synthetic study")
        self.cli("set", "language", "--text", "Korean", "--source", "Synthetic change")
        result = self.cli("context")
        self.assertFalse(result["ready"])
        self.assertEqual(result["pending"]["level"]["status"], "stale")
        self.assertEqual(result["usable"]["minutes"]["value"], 20)

    def test_multi_goal_discovery_requires_explicit_selection(self):
        template = custom_template()
        template["tasks"]["practice"] = {"label": "Practice", "required": ["language"], "optional": []}
        self.path.write_text(json.dumps(template), encoding="utf-8")
        result = self.init()
        self.assertIsNone(result["questions"])
        self.assertEqual(len(self.cli("tasks")["tasks"]), 2)
        with self.assertRaises(core.ContextError):
            self.cli("context")
        self.assertEqual(self.cli("context", "--task", "practice")["task"], "practice")
        self.assertEqual(self.cli("questions", "--task", "practice")["questions"][0]["field"], "language")

    def test_invalid_task_prevents_initialization(self):
        with self.assertRaises(core.ContextError):
            self.init("--task", "invalid")
        self.assertFalse(self.store.path("study").exists())

    def test_invalid_template_prevents_writes(self):
        template = custom_template()
        template["fields"]["language"]["command"] = "echo invalid"
        self.path.write_text(json.dumps(template), encoding="utf-8")
        for args in (("template", "--file", str(self.path)),
                     ("init", "--label", "Synthetic", "--template", str(self.path))):
            with self.assertRaises(core.ContextError):
                self.cli(*args)
        self.assertFalse(self.store.root.exists())

    def test_existing_pc_default_still_works(self):
        self.cli("init", "--label", "Synthetic PC")
        self.assertEqual(self.cli("context")["task"], "choose-model")
        self.assertEqual(len(self.cli("tasks")["tasks"]), 3)


if __name__ == "__main__":
    unittest.main()
