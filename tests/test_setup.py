"""Onboarding tests with synthetic accounts, no real tokens or network."""

import copy
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from test_context import core, Store, profile
from test_github_sync import FakeAPI
from context_foundry import setup, github_sync as gs
from context_foundry.cli import parser, run, read_template


class SetupAPI(FakeAPI):
    def __init__(self, exists=False):
        super().__init__()
        self.exists = exists
        self.created = 0

    def __call__(self, method, path, payload=None, missing_ok=False):
        if method == "GET" and path == "/user":
            return {"login": "owner"}
        if method == "POST" and path == "/user/repos":
            self.created += 1
            if self.exists or payload["private"] is not True or payload["auto_init"] is not True:
                raise core.ContextError("invalid synthetic creation")
            self.exists = True
            return copy.deepcopy(self.info)
        if method == "GET" and path == "/repos/owner/context-foundry-data" and not self.exists:
            if missing_ok:
                return None
            raise core.ContextError("missing")
        return super().__call__(method, path, payload, missing_ok)


class SetupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.a = Store(Path(self.temp.name) / "a")
        self.b = Store(Path(self.temp.name) / "b")
        self.api = SetupAPI()
        token = mock.patch.object(setup, "token_for", return_value="synthetic_token")
        token.start()
        self.addCleanup(token.stop)

    def onboard(self, store=None, **kwargs):
        if kwargs.get("github") and kwargs.get("apply") and "repo" not in kwargs:
            kwargs["repo"] = "owner/context-foundry-data"
        return setup.onboard(store or self.a, read_template(), transport=self.api, **kwargs)

    def test_preview_creates_nothing_then_apply_creates_private_once(self):
        args = dict(github=True, auth="gh", create=True, device="mac", label="Synthetic Mac")
        plan = self.onboard(**args)
        self.assertEqual(plan["repository_action"], "create-private")
        self.assertFalse(self.a.root.exists())
        self.assertEqual(self.api.created, 0)
        actual = self.onboard(**args, apply=True)
        self.assertEqual(actual["repository_action"], "created-private")
        self.assertEqual(self.api.created, 1)
        self.assertEqual(self.api.files, {})
        self.assertEqual(self.a.load("mac")["subject"]["label"], "Synthetic Mac")
        config = setup.read_settings(self.a)
        self.assertEqual(config["default_profile"], "mac")
        self.assertEqual(config["github"]["repo"], "owner/context-foundry-data")
        self.assertNotIn("synthetic_token", (self.a.root / "settings.json").read_text())
        self.onboard(**args, apply=True)
        self.assertEqual(self.api.created, 1)

    def test_two_devices_reuse_same_private_repo(self):
        self.onboard(github=True, create=True, device="mac", label="Mac", apply=True)
        self.onboard(self.b, github=True, create=True, device="win", label="Windows", apply=True)
        self.assertEqual(self.api.created, 1)
        self.assertEqual(setup.read_settings(self.a)["github"]["repo_id"],
                         setup.read_settings(self.b)["github"]["repo_id"])
        self.assertEqual(setup.read_settings(self.b)["default_profile"], "win")

    def test_default_profile_without_network(self):
        with mock.patch.object(setup, "token_for", side_effect=AssertionError("unexpected token")):
            self.onboard(device="local", label="Local", apply=True)
            args = parser().parse_args(["--store", str(self.a.root), "context"])
            self.assertEqual(run(args)["profile_id"], "local")
            self.assertIsNone(setup.read_settings(self.a)["github"])

    def test_existing_profile_preserved_and_explicit_override(self):
        self.a.create(profile())
        before = self.a.path("test").read_bytes()
        self.onboard(device="test", apply=True)
        self.assertEqual(self.a.path("test").read_bytes(), before)
        self.onboard(device="other", label="Other", apply=True)
        args = parser().parse_args(["--store", str(self.a.root), "--profile", "test", "context"])
        self.assertEqual(run(args)["profile_id"], "test")

    def test_initial_github_apply_requires_previewed_repository(self):
        with self.assertRaises(core.ContextError):
            setup.onboard(self.a, read_template(), github=True, create=True, apply=True, transport=self.api)
        self.assertEqual(self.api.created, 0)
        self.assertFalse((self.a.root / "settings.json").exists())

    def test_create_requires_explicit_permission(self):
        with self.assertRaises(core.ContextError):
            self.onboard(github=True, apply=True)
        self.assertEqual(self.api.created, 0)
        self.assertFalse((self.a.root / "settings.json").exists())

    def test_public_fork_or_other_owner_rejected(self):
        self.api.exists = True
        for values in ({"private": False}, {"fork": True}, {"visibility": "internal"}):
            old = copy.deepcopy(self.api.info)
            self.api.info.update(values)
            with self.assertRaises(core.ContextError):
                self.onboard(github=True, create=True, apply=True)
            self.api.info = old
        with self.assertRaises(core.ContextError):
            self.onboard(github=True, repo="other/context-foundry-data", create=True, apply=True)
        self.assertFalse((self.a.root / "settings.json").exists())
        self.assertEqual(self.api.created, 0)

    def test_configured_remote_identity_checked(self):
        self.onboard(github=True, create=True, apply=True)
        settings = setup.read_settings(self.a)
        remote = gs.GitHub("owner/context-foundry-data", "synthetic_token", self.api)
        with mock.patch.object(gs, "GitHub", return_value=remote):
            self.assertIs(setup.configured_remote(settings), remote)
            with self.assertRaises(core.ContextError):
                setup.configured_remote(settings, "owner/other")
            remote.identity["repo_id"] = 999
            with self.assertRaises(core.ContextError):
                setup.configured_remote(settings)

    def test_remote_collision_refuses_new_device(self):
        self.api.exists = True
        self.api.files["profiles/test.json"] = gs.encode(profile())
        with self.assertRaises(core.ContextError):
            self.onboard(github=True, device="test", label="Wrong device", apply=True)
        self.assertFalse(self.a.path("test").exists())
        self.assertFalse((self.a.root / "settings.json").exists())

    def test_generated_device_id_can_be_applied(self):
        plan = self.onboard(label="Synthetic workstation")
        self.assertTrue(plan["default_profile"].startswith("device-"))
        self.onboard(device=plan["default_profile"], label="Synthetic workstation", apply=True)
        self.assertEqual(setup.read_settings(self.a)["default_profile"], plan["default_profile"])

    def test_changed_destination_or_label_refused(self):
        self.onboard(github=True, create=True, device="mac", label="Mac", apply=True)
        before = (self.a.root / "settings.json").read_bytes()
        for kwargs in ({"github": True, "repo": "owner/other"}, {"device": "mac", "label": "Other"}):
            with self.assertRaises(core.ContextError):
                self.onboard(apply=True, **kwargs)
        self.assertEqual((self.a.root / "settings.json").read_bytes(), before)

    def test_invalid_settings_not_replaced(self):
        self.a.root.mkdir()
        path = self.a.root / "settings.json"
        path.write_text("{broken")
        with self.assertRaises(core.ContextError):
            self.onboard(apply=True)
        self.assertEqual(path.read_text(), "{broken")


class AuthTests(unittest.TestCase):
    def test_gh_credential_is_captured_and_account_pinned(self):
        with mock.patch("context_foundry.setup.subprocess.run") as child:
            child.return_value.stdout = "synthetic_token\n"
            self.assertEqual(setup.token_for("gh", "owner"), "synthetic_token")
            argv = child.call_args.args[0]
            self.assertEqual(argv, ["gh", "auth", "token", "--hostname", "github.com", "--user", "owner"])
            self.assertTrue(child.call_args.kwargs["capture_output"])
            self.assertNotIn("GH_TOKEN", child.call_args.kwargs["env"])

    def test_gh_error_does_not_echo_child_output(self):
        import subprocess
        with mock.patch("context_foundry.setup.subprocess.run",
                        side_effect=subprocess.CalledProcessError(1, ["gh"], stderr="synthetic_secret")):
            with self.assertRaises(core.ContextError) as error:
                setup.token_for("gh")
            self.assertNotIn("synthetic_secret", str(error.exception))


class InstallerTests(unittest.TestCase):
    def test_hermes_and_custom_install_copy(self):
        import subprocess
        import sys
        from test_context import ROOT
        with tempfile.TemporaryDirectory() as root:
            for agent in ("hermes", "custom"):
                directory = Path(root) / agent
                args = [sys.executable, str(ROOT / "tools/install_skill.py"),
                        "--agent", agent, "--skills-dir", str(directory)]
                self.assertEqual(subprocess.run(args, capture_output=True).returncode, 0)
                self.assertFalse(directory.exists())
                self.assertEqual(subprocess.run(args + ["--apply"], capture_output=True).returncode, 0)
                entry = directory / "context-foundry/scripts/context.py"
                result = subprocess.run([sys.executable, str(entry), "--version"], capture_output=True)
                self.assertEqual(result.stdout.strip(), b"0.2.0")
                self.assertEqual(subprocess.run(args + ["--apply"], capture_output=True).returncode, 2)
            result = subprocess.run([sys.executable, str(ROOT / "tools/install_skill.py"),
                                     "--agent", "custom"], capture_output=True)
            self.assertEqual(result.returncode, 2)


if __name__ == "__main__":
    unittest.main()
