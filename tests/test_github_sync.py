"""Synthetic two-device synchronization tests. No live GitHub access."""
import base64
import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from test_context import core, Store, profile, put, T0, T2
from context_foundry import github_sync as gs
from context_foundry.cli import parser, run


class FakeAPI:
    def __init__(self):
        self.info = {"private": True, "visibility": "private", "fork": False,
                     "id": 123, "full_name": "owner/context-foundry-data",
                     "default_branch": "main", "archived": False}
        self.files = {}
        self.calls = []
        self.race = False

    def __call__(self, method, path, payload=None, missing_ok=False):
        self.calls.append((method, path))
        endpoint = "/repos/owner/context-foundry-data"
        if path == endpoint and method == "GET":
            return copy.deepcopy(self.info)
        name = path.split("?", 1)[0][len(endpoint + "/contents/"):]
        if name == "profiles" and method == "GET":
            return [{"name": Path(k).name, "path": k, "type": "file"} for k in self.files] or None
        raw = self.files.get(name)
        if method == "GET":
            if raw is None:
                return None
            return {"type": "file", "path": name, "encoding": "base64", "size": len(raw),
                    "sha": gs.blob_sha(raw), "content": base64.b64encode(raw).decode()}
        if method == "PUT":
            if self.race or payload.get("sha") != (gs.blob_sha(raw) if raw is not None else None):
                raise core.ContextError("GitHub rejected conflicting write")
            self.files[name] = base64.b64decode(payload["content"])
            return {"content": {"sha": gs.blob_sha(self.files[name])}}
        raise AssertionError("Unexpected request")


class SyncTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.a = Store(Path(self.temp.name) / "a")
        self.b = Store(Path(self.temp.name) / "b")
        self.a.create(profile())
        self.api = FakeAPI()
        self.remote = gs.GitHub("owner/context-foundry-data", "synthetic_token", self.api)

    def sync(self, store, action, apply=False, confirm=False):
        return gs.sync(store, "test", self.remote, action, apply, confirm)

    def push(self, store):
        return self.sync(store, "push", True, True)

    def pull(self, store):
        return self.sync(store, "pull", True)

    def edit(self, store, value):
        store.update("test", lambda p: put(p, "llm.model", value, time=T2))

    def test_preview_no_write_and_confirmation_required(self):
        self.assertEqual(self.sync(self.a, "push")["status"], "local-only")
        self.assertEqual(self.api.files, {})
        self.assertFalse(gs._state_path(self.a, "test").exists())
        with self.assertRaises(core.ContextError):
            self.sync(self.a, "push", True)
        self.assertEqual(self.api.files, {})

    def test_two_devices_roundtrip_and_listing(self):
        self.edit(self.a, "model-a")
        self.push(self.a)
        self.assertEqual(self.remote.list_profiles(), ["test"])
        self.assertEqual(self.sync(self.b, "pull")["status"], "remote-only")
        self.assertFalse(self.b.path("test").exists())
        self.pull(self.b)
        self.assertEqual(self.a.load("test"), self.b.load("test"))
        self.edit(self.b, "model-b")
        self.assertEqual(self.sync(self.b, "status")["status"], "local-ahead")
        self.push(self.b)
        self.assertEqual(self.sync(self.a, "status")["status"], "remote-ahead")
        self.pull(self.a)
        self.assertEqual(self.a.load("test"), self.b.load("test"))

    def test_divergence_never_overwrites(self):
        self.push(self.a)
        self.pull(self.b)
        self.edit(self.a, "a")
        self.edit(self.b, "b")
        self.push(self.a)
        self.assertEqual(self.sync(self.b, "status")["status"], "conflict")
        original = self.b.path("test").read_bytes()
        remote = copy.deepcopy(self.api.files)
        for action in ("push", "pull"):
            with self.assertRaises(core.ContextError):
                self.sync(self.b, action, True, action == "push")
        self.assertEqual(self.b.path("test").read_bytes(), original)
        self.assertEqual(self.api.files, remote)

    def test_unbound_same_name_is_conflict(self):
        self.push(self.a)
        self.b.create(profile())
        self.edit(self.b, "other")
        self.assertEqual(self.sync(self.b, "status")["status"], "conflict")

    def test_missing_bound_side_never_resurrects(self):
        self.push(self.a)
        self.api.files.clear()
        self.assertEqual(self.sync(self.a, "status")["status"], "conflict")
        with self.assertRaises(core.ContextError):
            self.push(self.a)

    def test_remote_race_does_not_advance_base(self):
        self.push(self.a)
        state = gs._state_path(self.a, "test").read_bytes()
        self.edit(self.a, "new")
        self.api.race = True
        with self.assertRaises(core.ContextError):
            self.push(self.a)
        self.assertEqual(gs._state_path(self.a, "test").read_bytes(), state)
        self.assertEqual(self.sync(self.a, "status")["status"], "local-ahead")

    def test_interrupted_state_write_recovers_when_equal(self):
        with mock.patch.object(gs, "_save_state", side_effect=OSError("synthetic failure")):
            with self.assertRaises(OSError):
                self.push(self.a)
        self.assertEqual(self.sync(self.a, "status")["status"], "in-sync")
        self.push(self.a)
        self.assertTrue(gs._state_path(self.a, "test").exists())
        self.edit(self.a, "new")
        self.assertEqual(self.sync(self.a, "status")["status"], "local-ahead")

    def test_private_only_and_recheck_before_upload(self):
        for changes in ({"private": False, "visibility": "public"}, {"visibility": "internal"}, {"fork": True}):
            api = FakeAPI()
            api.info.update(changes)
            with self.assertRaises(core.ContextError):
                gs.GitHub("owner/context-foundry-data", "synthetic_token", api)
        self.api.info["private"] = False
        with self.assertRaises(core.ContextError):
            self.push(self.a)
        self.assertEqual(self.api.files, {})

    def test_repo_identity_binding(self):
        self.push(self.a)
        self.api.info["id"] = 124
        replacement = gs.GitHub("owner/context-foundry-data", "synthetic_token", self.api)
        with self.assertRaises(core.ContextError):
            gs.sync(self.a, "test", replacement, "status")

    def test_invalid_remote_preserves_local(self):
        self.api.files["profiles/test.json"] = b'{"invalid":true}'
        original = self.a.path("test").read_bytes()
        with self.assertRaises(core.ContextError):
            self.pull(self.a)
        self.assertEqual(self.a.path("test").read_bytes(), original)

    def test_forget_is_local_only(self):
        self.edit(self.a, "synthetic-model")
        self.push(self.a)
        self.a.update("test", lambda p: core.forget(p, "llm.model"))
        self.assertIn(b"synthetic-model", self.api.files["profiles/test.json"])
        self.assertEqual(self.sync(self.a, "status")["status"], "local-ahead")
        self.push(self.a)
        self.assertNotIn(b"synthetic-model", self.api.files["profiles/test.json"])

    def test_local_profile_list_has_no_network(self):
        with mock.patch.object(gs, "GitHub", side_effect=AssertionError("network called")):
            result = run(parser().parse_args(["--store", str(self.a.root), "profiles"]))
        self.assertEqual([p["profile_id"] for p in result["profiles"]], ["test"])

    def test_cli_requires_consent_before_network(self):
        with mock.patch.object(gs, "GitHub", side_effect=AssertionError("network called")):
            args = parser().parse_args(["--store", str(self.a.root), "--profile", "test",
                                        "github", "push", "--repo", "owner/context-foundry-data", "--apply"])
            with self.assertRaises(core.ContextError):
                run(args)

    def test_no_credentials_or_source_repo(self):
        for repo in ("https://example.test/data", "owner/../data", "owner/context-foundry"):
            with self.assertRaises(core.ContextError):
                gs.GitHub(repo, "synthetic_token", self.api)
        with self.assertRaises(core.ContextError):
            gs.GitHub("owner/context-foundry-data", "", self.api)


if __name__ == "__main__":
    unittest.main()
