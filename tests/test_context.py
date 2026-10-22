import copy
import datetime as dt
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills/context-foundry/scripts"
sys.path.insert(0, str(SCRIPTS))
from context_foundry import core, collectors
from context_foundry.cli import read_template, demo
from context_foundry.storage import Store

T0 = "2020-01-01T00:00:00+00:00"
T1 = "2020-01-02T00:00:00+00:00"
T2 = "2020-01-03T00:00:00+00:00"


def profile():
    return core.new_profile("test", "Synthetic test workstation", "native", read_template())


def put(p, field, value, kind="user_reported", time=T0):
    return core.record(p, field, value, kind, "Synthetic test source", time)


def measured_profile():
    p = profile()
    for field, value in {
        "hardware.os": "Test OS", "hardware.arch": "arm64", "hardware.cpu": "Test CPU", "hardware.memory_gib": 32,
        "llm.engine": "test-engine", "llm.engine_version": "1.0", "llm.model": "model-a", "llm.quantization": "Q4",
        "llm.context_tokens": 4096, "benchmark.input_tokens": 256, "benchmark.output_tokens": 128,
        "benchmark.cache": "cold", "benchmark.concurrency": 1, "benchmark.samples": 3,
    }.items():
        put(p, field, value)
    put(p, "preferences.priority", "speed", "preference")
    put(p, "performance.tokens_per_second", 42.0, "measured", T1)
    return p


class BehaviorTests(unittest.TestCase):
    def test_synthetic_demo_model_change(self):
        result = demo()
        for key in ("synthetic", "before_ready", "old_speed_excluded", "hardware_still_current", "old_result_retained_for_history"):
            self.assertTrue(result[key], key)
        self.assertFalse(result["after_ready"])

    def test_model_change_invalidates_settings_and_speed(self):
        p = measured_profile()
        put(p, "llm.model", "model-b", time=T2)
        result = core.context(p, "speed-up")
        self.assertFalse(result["ready"])
        for field in ("llm.quantization", "llm.context_tokens", "performance.tokens_per_second"):
            self.assertEqual(result["pending"][field]["status"], "stale")
            self.assertNotIn(field, result["usable"])
        self.assertIn("hardware.memory_gib", result["usable"])
        self.assertEqual(core.latest(p, "performance.tokens_per_second")["value"], 42.0)

    def test_engine_change_invalidates_version(self):
        p = measured_profile()
        put(p, "llm.engine", "other-engine", time=T2)
        self.assertEqual(core.state(p, "llm.engine_version")["status"], "stale")

    def test_unchanged_confirmation_does_not_invalidate(self):
        p = measured_profile()
        put(p, "llm.model", "model-a", time=T2)
        self.assertTrue(core.context(p, "compare-speed")["ready"])

    def test_changed_back_is_not_automatic_revalidation(self):
        p = measured_profile()
        put(p, "llm.model", "model-b", time=T2)
        put(p, "llm.model", "model-a", time=T2)
        self.assertFalse(core.context(p, "compare-speed")["ready"])

    def test_comparison_includes_condition_values(self):
        result = core.context(measured_profile(), "compare-speed")
        for field in ("benchmark.cache", "benchmark.input_tokens", "llm.engine_version", "hardware.memory_gib"):
            self.assertIn(field, result["usable"])

    def test_context_excludes_unrelated_values(self):
        result = core.context(measured_profile(), "choose-model")
        self.assertNotIn("performance.tokens_per_second", result["usable"])
        self.assertNotIn("benchmark.cache", result["usable"])

    def test_inference_is_not_usable(self):
        p = measured_profile()
        put(p, "hardware.memory_gib", 64, "inferred")
        self.assertEqual(core.state(p, "hardware.memory_gib")["status"], "unconfirmed")
        self.assertNotIn("hardware.memory_gib", core.context(p, "choose-model")["usable"])

    def test_unknown_is_deferred_without_false_ready(self):
        p = profile()
        core.record(p, "llm.engine", None, "unknown", "User skipped", reason="not sure")
        result = core.questions(p, "choose-model", 10)
        self.assertFalse(result["ready"])
        self.assertIn("llm.engine", [q["field"] for q in result["deferred"]])
        self.assertNotIn("llm.engine", [q["field"] for q in result["questions"]])

    def test_questions_obey_limit_and_have_purpose(self):
        result = core.questions(profile(), "choose-model", 2)
        self.assertEqual(len(result["questions"]), 2)
        self.assertTrue(all(q["why"] for q in result["questions"]))

    def test_measurement_needs_conditions_and_actual_time(self):
        p = profile()
        with self.assertRaises(core.ContextError):
            put(p, "performance.tokens_per_second", 42.0, "measured")
        with self.assertRaises(core.ContextError):
            core.record(p, "hardware.memory_gib", 32, "observed", "tool")

    def test_measurement_cannot_predate_conditions(self):
        p = measured_profile()
        with self.assertRaises(core.ContextError):
            put(p, "performance.tokens_per_second", 41.0, "measured", "2019-01-01T00:00:00Z")

    def test_intermediate_condition_cannot_predate_dependency(self):
        p = profile()
        put(p, "llm.engine", "engine", time=T2)
        with self.assertRaises(core.ContextError):
            put(p, "llm.engine_version", "1.0", time=T0)

    def test_ttl_expires_without_rewriting_observation(self):
        p = profile()
        p["template"]["fields"]["hardware.os"]["ttl_seconds"] = 60
        put(p, "hardware.os", "Test OS")
        self.assertEqual(core.state(p, "hardware.os", core.timestamp(T0) + dt.timedelta(seconds=61))["status"], "stale")
        self.assertEqual(core.latest(p, "hardware.os")["observed_at"], T0)

    def test_forget_removes_history_and_dependents(self):
        p = measured_profile()
        put(p, "llm.model", "model-b", time=T2)
        removed = core.forget(p, "llm.model")
        self.assertIn("performance.tokens_per_second", removed)
        self.assertIn("llm.quantization", removed)
        self.assertNotIn("llm.model", p["fields"])
        self.assertNotIn("model-a", json.dumps(p))
        self.assertEqual(core.state(p, "hardware.memory_gib")["status"], "current")

    def test_preferences_are_not_observed_facts(self):
        with self.assertRaises(core.ContextError):
            put(profile(), "preferences.priority", "speed", "observed")

    def test_observation_and_recording_dates_are_separate(self):
        p = profile()
        observation = put(p, "llm.engine", "engine")
        self.assertEqual(observation["observed_at"], T0)
        self.assertGreater(core.timestamp(observation["recorded_at"]), core.timestamp(T0))


class ValidationTests(unittest.TestCase):
    def test_arbitrary_commands_and_unknown_collectors_are_rejected(self):
        for key, value in (("shell", "echo unsafe"), ("collector", "shell")):
            template = read_template()
            template["fields"]["hardware.os"][key] = value
            with self.assertRaises(core.ContextError):
                core.validate_template(template)

    def test_cycle_is_rejected(self):
        template = read_template()
        template["fields"]["llm.engine"]["depends_on"] = ["llm.engine_version"]
        with self.assertRaises(core.ContextError):
            core.validate_template(template)

    def test_malformed_template_types_fail_cleanly(self):
        for key, value in (("type", []), ("kinds", [[]]), ("collector", {}), ("minimum", 10**1000)):
            template = read_template()
            template["fields"]["hardware.os"][key] = value
            with self.assertRaises(core.ContextError):
                core.validate_template(template)

    def test_rejects_boolean_nan_huge_and_negative_numbers(self):
        for value in (True, float("nan"), float("inf"), 10**1000, -1):
            with self.subTest(value_type=type(value).__name__):
                with self.assertRaises(core.ContextError):
                    put(profile(), "hardware.memory_gib", value)

    def test_secret_marker_rejected_without_echo(self):
        secret = "ghp_" + "a" * 30
        with self.assertRaises(core.ContextError) as error:
            put(profile(), "llm.engine", secret)
        self.assertNotIn(secret, str(error.exception))

    def test_future_and_naive_dates_rejected(self):
        for value in ("2020-01-01", "2999-01-01T00:00:00Z"):
            with self.assertRaises(core.ContextError):
                put(profile(), "llm.engine", "engine", time=value)


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = Store(self.temp.name)
        self.store.create(measured_profile())

    def test_roundtrip_preserves_sources_and_types(self):
        p = self.store.load("test")
        self.assertEqual(core.latest(p, "performance.tokens_per_second")["kind"], "measured")
        self.assertTrue(core.context(p, "compare-speed")["ready"])

    def test_duplicate_init_never_overwrites(self):
        with self.assertRaises(core.ContextError):
            self.store.create(profile())
        self.assertTrue(core.context(self.store.load("test"), "compare-speed")["ready"])

    def test_write_failure_preserves_original_and_cleans_temporary(self):
        original = self.store.path("test").read_bytes()
        with mock.patch("context_foundry.storage.os.replace", side_effect=OSError("disk error")):
            with self.assertRaises(OSError):
                self.store.update("test", lambda p: put(p, "llm.model", "other", time=T2))
        self.assertEqual(self.store.path("test").read_bytes(), original)
        self.assertEqual(list(self.store.directory.glob(".pending-*")), [])
        self.assertEqual(list(self.store.directory.glob("*.lock")), [])

    def test_lock_and_revision_conflict_do_not_overwrite(self):
        with self.store.lock("test"):
            with self.assertRaises(core.ContextError):
                self.store.update("test", lambda p: None)
        self.store.update("test", lambda p: None, expected_revision=0)
        with self.assertRaises(core.ContextError):
            self.store.update("test", lambda p: None, expected_revision=0)
        self.assertEqual(self.store.load("test")["revision"], 1)

    def test_private_data_cannot_enter_git_checkout(self):
        directory = Path(self.temp.name) / "repo"
        (directory / ".git").mkdir(parents=True)
        with self.assertRaises(core.ContextError):
            Store(directory / "private")

    def test_profile_traversal_and_symlink_rejected(self):
        with self.assertRaises(core.ContextError):
            self.store.load("../test")
        target = self.store.directory / "alias.json"
        try:
            target.symlink_to(self.store.path("test"))
        except OSError:
            self.skipTest("Symlink creation is unavailable for this account")
        with self.assertRaises(core.ContextError):
            self.store.load("alias")

    def test_broken_json_is_preserved(self):
        path = self.store.path("test")
        path.write_text("{broken")
        with self.assertRaises(core.ContextError):
            self.store.update("test", lambda p: None)
        self.assertEqual(path.read_text(), "{broken")

    def test_future_stored_timestamp_is_rejected_without_rewrite(self):
        for key in ("observed_at", "recorded_at"):
            p = measured_profile()
            p["fields"]["hardware.os"][0][key] = "2099-01-01T00:00:00Z"
            path = self.store.path("test")
            path.write_text(json.dumps(p))
            original = path.read_bytes()
            with self.assertRaises(core.ContextError):
                self.store.load("test")
            self.assertEqual(path.read_bytes(), original)

    def test_profile_is_private_on_posix(self):
        if os.name != "nt":
            self.assertEqual(self.store.path("test").stat().st_mode & 0o777, 0o600)


class CLITests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.prefix = [sys.executable, str(SCRIPTS / "context.py"), "--store", self.temp.name, "--profile", "cli"]

    def command(self, *args):
        return subprocess.run(self.prefix + list(args), capture_output=True, text=True, encoding="utf-8")

    def test_new_processes_reuse_saved_context(self):
        self.assertEqual(self.command("init", "--label", "Synthetic workstation").returncode, 0)
        self.assertEqual(self.command("set", "llm.engine", "--text", "demo", "--source", "User test").returncode, 0)
        result = json.loads(self.command("context").stdout)
        self.assertEqual(result["usable"]["llm.engine"]["value"], "demo")
        self.assertFalse(result["ready"])

    def test_malformed_input_returns_json_error_without_changes(self):
        self.command("init", "--label", "Synthetic workstation")
        for value in ("NaN", "true", "9" * 1001, "invalid"):
            response = self.command("set", "hardware.memory_gib", "--value", value, "--source", "test")
            self.assertEqual(response.returncode, 2)
            self.assertIn("error", json.loads(response.stderr))
            self.assertNotIn("Traceback", response.stderr)
        self.assertEqual(json.loads(self.command("verify").stdout)["revision"], 0)

    def test_preview_does_not_write_and_apply_requires_subject_confirmation(self):
        self.command("init", "--label", "Synthetic workstation")
        response = self.command("collect")
        self.assertEqual(response.returncode, 0)
        self.assertFalse(json.loads(response.stdout)["applied"])
        self.assertEqual(self.command("collect", "--apply").returncode, 2)
        self.assertEqual(json.loads(self.command("verify").stdout)["revision"], 0)

    def test_forget_preview_and_apply(self):
        self.command("init", "--label", "Synthetic workstation")
        self.command("set", "llm.model", "--text", "private-name", "--source", "test")
        self.assertFalse(json.loads(self.command("forget", "llm.model").stdout)["applied"])
        self.assertIn("private-name", self.command("show").stdout)
        self.assertEqual(self.command("forget", "llm.model", "--apply").returncode, 0)
        self.assertNotIn("private-name", self.command("show").stdout)

    def test_install_copy_runs_and_refuses_overwrite(self):
        destination = Path(self.temp.name) / "skills"
        install = [sys.executable, str(ROOT / "tools/install_skill.py"), "--agent", "codex", "--skills-dir", str(destination)]
        preview = subprocess.run(install, capture_output=True, text=True)
        self.assertEqual(preview.returncode, 0)
        self.assertFalse(destination.exists())
        self.assertEqual(subprocess.run(install + ["--apply"], capture_output=True).returncode, 0)
        entry = destination / "context-foundry/scripts/context.py"
        result = subprocess.run([sys.executable, str(entry), "demo"], capture_output=True, text=True, encoding="utf-8")
        self.assertTrue(json.loads(result.stdout)["old_speed_excluded"])
        self.assertEqual(subprocess.run(install + ["--apply"], capture_output=True).returncode, 2)


if __name__ == "__main__":
    unittest.main()
