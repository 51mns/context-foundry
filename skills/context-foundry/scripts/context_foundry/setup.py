"""Explicit onboarding, with a local non-secret configuration and optional GitHub provisioning."""

import contextlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import uuid

from . import core, github_sync as gs

DEFAULT_REPO = "context-foundry-data"


def _path(store):
    path = store.root / "settings.json"
    if path.is_symlink():
        raise core.ContextError("Settings cannot be a symlink.")
    return path


def read_settings(store):
    try:
        with _path(store).open("rb") as handle:
            raw = handle.read(8193)
    except FileNotFoundError:
        return {"schema_version": 1, "default_profile": "default", "github": None}
    try:
        if len(raw) > 8192:
            raise ValueError()
        settings = json.loads(raw)
        if (not isinstance(settings, dict) or
                set(settings) != {"schema_version", "default_profile", "github"} or
                type(settings["schema_version"]) is not int or settings["schema_version"] != 1):
            raise ValueError()
        core.identifier(settings["default_profile"])
        github = settings["github"]
        if github is not None:
            if (not isinstance(github, dict) or set(github) != {"repo", "repo_id", "branch", "auth"} or
                    github["auth"] not in ("env", "gh") or type(github["repo_id"]) is not int or
                    github["repo_id"] <= 0 or not isinstance(github["branch"], str) or
                    not github["branch"] or len(github["branch"]) > 255):
                raise ValueError()
            gs.repo_endpoint(github["repo"])
            if github["repo"] != github["repo"].lower():
                raise ValueError()
        return settings
    except (ValueError, TypeError, UnicodeError, RecursionError):
        raise core.ContextError("Invalid settings; preserve the file and inspect it. No defaults were silently substituted.") from None


@contextlib.contextmanager
def settings_lock(store):
    store.root.mkdir(parents=True, mode=0o700, exist_ok=True)
    lock = store.root / "settings.lock"
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        raise core.ContextError("Settings are locked. Verify that no setup is active before removing an abandoned lock.") from None
    try:
        with os.fdopen(fd, "w") as handle:
            handle.write(str(os.getpid()))
        yield
    finally:
        lock.unlink(missing_ok=True)


def save_settings(store, settings):
    path = _path(store)
    fd, temporary = tempfile.mkstemp(prefix=".settings-pending-", dir=store.root)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write((json.dumps(settings, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def token_for(auth, owner=None):
    if auth == "env":
        return gs.APIClient().token
    if auth != "gh":
        raise core.ContextError("Unknown GitHub authentication mode.")
    # The host AI never sees stdout/stderr of this private child process.
    argv = ["gh", "auth", "token", "--hostname", "github.com"]
    if owner:
        argv.extend(["--user", owner])
    env = {**os.environ, "GH_PROMPT_DISABLED": "1"}
    # Only use gh's selected stored account, never an unrelated CI environment token.
    for key in ("GH_TOKEN", "GITHUB_TOKEN", "GH_DEBUG"):
        env.pop(key, None)
    try:
        result = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True,
                                text=True, timeout=20, env=env, check=True)
    except (OSError, subprocess.SubprocessError, UnicodeError):
        raise core.ContextError("GitHub CLI authentication is unavailable. Run gh auth login --hostname github.com yourself, or choose --auth env.") from None
    return gs.APIClient(result.stdout.strip()).token


def _identity(config):
    return {key: config[key] for key in ("repo", "repo_id", "branch")}


def configured_remote(settings, explicit_repo=None):
    config = settings["github"]
    if config is None:
        if not explicit_repo:
            raise core.ContextError("No GitHub destination configured. Run setup --github or specify --repo.")
        return gs.GitHub(explicit_repo)
    if explicit_repo is not None:
        gs.repo_endpoint(explicit_repo)
        if explicit_repo.lower() != config["repo"]:
            raise core.ContextError("This store has a different configured destination. Use a separate --store.")
    token = token_for(config["auth"], config["repo"].split("/")[0])
    remote = gs.GitHub(config["repo"], token)
    if remote.identity != _identity(config):
        raise core.ContextError("Configured repository identity or branch changed. Use a separate store after checking the destination.")
    return remote


def onboard(store, template, *, github=False, repo=None, auth=None, create=False,
            device=None, label=None, apply=False, transport=None):
    """Preview by default. Never push data, collect hardware or install dependencies."""
    if not github and (repo is not None or auth is not None or create):
        raise core.ContextError("--repo, --auth and --create require --github.")
    if label is not None:
        core.text(label, "subject label", 200)
    guard = settings_lock(store) if apply else contextlib.nullcontext()
    with guard:
        current = read_settings(store)
        config = current["github"]
        if github and apply and config is None and repo is None:
            raise core.ContextError("Initial GitHub apply requires the explicit --repo shown in preview, to prevent account mixups.")
        configured = _path(store).exists()
        chosen = device or current["default_profile"]
        # A fresh labelled installation can generate a unique profile ID.
        if label is not None and device is None and not configured:
            chosen = "device-" + uuid.uuid4().hex
        core.identifier(chosen)
        exists = store.path(chosen).exists()
        register = device is not None or label is not None
        if register and exists:
            subject = store.load(chosen)["subject"]
            if subject["environment"] != "native" or (label is not None and subject["label"] != label):
                raise core.ContextError("Existing profile describes a different subject. Choose another device ID.")
        if register and not exists and label is None:
            raise core.ContextError("A new device needs a user-confirmed --label.")
        remote = None
        remote_plan = "unchanged" if config is not None else "local-only"
        target = config["repo"] if config else None
        if github:
            mode = auth or (config["auth"] if config else ("env" if os.environ.get("CF_GITHUB_TOKEN") else "gh"))
            if mode not in ("env", "gh"):
                raise core.ContextError("Unknown authentication mode.")
            if repo is not None:
                gs.repo_endpoint(repo)
            if config and repo is not None and config["repo"] != repo.lower():
                raise core.ContextError("A different destination requires a separate store.")
            owner_hint = config["repo"].split("/")[0] if config else (repo.split("/")[0] if repo else None)
            token = token_for(mode, owner_hint)
            api = transport or gs.APIClient(token)._request
            account = api("GET", "/user")
            owner = account.get("login") if isinstance(account, dict) else None
            if not isinstance(owner, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}", owner):
                raise core.ContextError("Could not verify the authenticated personal GitHub account.")
            target = config["repo"] if config else (repo or owner + "/" + DEFAULT_REPO).lower()
            endpoint = gs.repo_endpoint(target)
            if target.split("/")[0].lower() != owner.lower():
                raise core.ContextError("Setup only provisions repositories under the authenticated user's own account.")
            found = api("GET", endpoint, missing_ok=True)
            if found is None:
                if config:
                    raise core.ContextError("Configured repository is missing or inaccessible. No replacement will be created.")
                remote_plan = "create-private" if create else "missing; use --create to authorize creation"
                if apply:
                    if not create:
                        raise core.ContextError("Repository missing or inaccessible. Preview with --create or create it manually.")
                    created = api("POST", "/user/repos", {"name": target.split("/")[1],
                                  "private": True, "auto_init": True,
                                  "description": "Private Context Foundry profile data"})
                    if (not isinstance(created, dict) or created.get("private") is not True or
                            not isinstance(created.get("full_name"), str) or
                            created["full_name"].lower() != target):
                        raise core.ContextError("Repository creation could not be verified. Inspect GitHub before retrying.")
                    remote = gs.GitHub(target, token, api)
                    if remote.identity["repo_id"] != created.get("id"):
                        raise core.ContextError("Created repository identity changed. Inspect GitHub before retrying.")
                    remote_plan = "created-private"
            else:
                remote = gs.GitHub(target, token, api)
                remote_plan = "reuse-private"
            if remote:
                if config and remote.identity != _identity(config):
                    raise core.ContextError("Configured repository identity or branch changed. No settings were changed.")
                config = {**remote.identity, "auth": mode}
        if register and not exists and remote:
            existing, _ = remote.read(chosen)
            if existing is not None:
                raise core.ContextError("Device ID already exists remotely. Choose a unique ID or explicitly pull it for read/use.")
        plan = {"applied": False, "store": str(store.root), "default_profile": chosen,
                "device_action": ("reuse" if exists else "create-local") if register else "unchanged",
                "repository": target, "repository_action": remote_plan,
                "auth": config["auth"] if config else (mode if github else None),
                "uploads_profile_data": False,
                "warning": gs.HISTORY_WARNING if github else None}
        if not apply:
            if label is not None and device is None and not configured:
                plan["note"] = "Use the displayed --device ID when applying this preview."
            if github and target is not None:
                plan["apply_repo"] = target
            return plan
        if register and not exists:
            store.create(core.new_profile(chosen, label, "native", template))
        settings = {"schema_version": 1, "default_profile": chosen, "github": config}
        save_settings(store, settings)
        return {**plan, "applied": True, "settings": str(_path(store))}
