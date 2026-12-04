"""Explicit, opt-in synchronization of profiles to a dedicated private GitHub repo."""

import base64
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, HTTPRedirectHandler, build_opener

from .core import ContextError, identifier, validate_profile

MAX_SYNC_BYTES = 750 * 1024
MAX_RESPONSE_BYTES = 2 * 1024 * 1024
REPO = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9_.-]{1,100}")
SHA = re.compile(r"[0-9a-f]{40}")
DIGEST = re.compile(r"[0-9a-f]{64}")
HISTORY_WARNING = ("The complete profile and its history are uploaded as plaintext. "
                   "GitHub commit history and copies may retain deleted data. "
                   "Do not synchronize secrets or information requiring complete erasure.")


def encode(profile):
    return (json.dumps(profile, ensure_ascii=False, sort_keys=True, indent=2,
                       allow_nan=False) + "\n").encode("utf-8")


def digest(profile):
    return hashlib.sha256(encode(profile)).hexdigest() if profile is not None else None


def blob_sha(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw,
                        usedforsecurity=False).hexdigest()


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def repo_endpoint(repo):
    if not isinstance(repo, str) or not REPO.fullmatch(repo):
        raise ContextError("Use an explicit GitHub owner/repository name, not a URL.")
    owner, name = repo.split("/")
    if name.lower() in {".", "..", "context-foundry"} or name.lower().endswith(".git"):
        raise ContextError("Use a separate private data repository, not the Skill repository.")
    return "/repos/" + quote(owner, safe="") + "/" + quote(name, safe="")


class APIClient:
    def __init__(self, token=None):
        self.token = token if token is not None else os.environ.get("CF_GITHUB_TOKEN", "")
        if not self.token or not re.fullmatch(r"[A-Za-z0-9_]+", self.token):
            raise ContextError("Set CF_GITHUB_TOKEN securely in the local environment. Never paste it into AI chat.")

    def _request(self, method, path, payload=None, missing_ok=False):
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        request = Request("https://api.github.com" + path, data=data, method=method, headers={
            "Authorization": "Bearer " + self.token,
            "Accept": "application/vnd.github+json",
            "Content-Type": "application/json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "context-foundry/0.2.0",
        })
        try:
            with build_opener(NoRedirect()).open(request, timeout=15) as response:
                raw = response.read(MAX_RESPONSE_BYTES + 1)
        except HTTPError as error:
            if error.code == 404 and missing_ok:
                return None
            if error.code in (409, 422):
                raise ContextError("GitHub rejected the write or detected a conflict. Inspect status before retrying.") from None
            raise ContextError(f"GitHub API returned HTTP {error.code}. Check access and rate limits.") from None
        except (URLError, TimeoutError, OSError):
            raise ContextError("GitHub request failed. A write may have completed; inspect status before retrying.") from None
        if len(raw) > MAX_RESPONSE_BYTES:
            raise ContextError("GitHub response exceeds the size limit.")
        try:
            return json.loads(raw)
        except (ValueError, UnicodeError, RecursionError):
            raise ContextError("GitHub returned an invalid response.") from None


class GitHub(APIClient):
    def __init__(self, repo, token=None, transport=None):
        self.endpoint = repo_endpoint(repo)
        self.repo = repo.lower()
        super().__init__(token)
        self.request = transport or self._request
        self.identity = self._destination()

    def _destination(self):
        info = self.request("GET", self.endpoint)
        if (not isinstance(info, dict) or info.get("private") is not True or
                info.get("visibility") != "private" or info.get("fork") is not False or
                info.get("archived") is True or info.get("disabled") is True):
            raise ContextError("Only an active, independent private GitHub data repository is allowed.")
        if (type(info.get("id")) is not int or info["id"] <= 0 or
                not isinstance(info.get("full_name"), str) or info["full_name"].lower() != self.repo or
                not isinstance(info.get("default_branch"), str) or not info["default_branch"]):
            raise ContextError("Cannot verify GitHub repository identity and default branch.")
        return {"repo": self.repo, "repo_id": info["id"], "branch": info["default_branch"]}

    def _path(self, profile_id):
        return "profiles/" + identifier(profile_id) + ".json"

    def _contents(self, path):
        return self.endpoint + "/contents/" + quote(path, safe="/")

    def _ref(self):
        return "?" + urlencode({"ref": self.identity["branch"]})

    def list_profiles(self):
        result = self.request("GET", self._contents("profiles") + self._ref(), missing_ok=True)
        if result is None:
            return []
        if not isinstance(result, list) or len(result) >= 1000:
            raise ContextError("Cannot enumerate profiles safely (GitHub directory limit or invalid directory).")
        profiles = []
        for item in result:
            if not isinstance(item, dict):
                raise ContextError("Malformed GitHub directory listing.")
            name = item.get("name")
            if item.get("type") == "file" and isinstance(name, str) and name.endswith(".json"):
                try:
                    profile_id = identifier(name[:-5])
                except ContextError:
                    continue
                if item.get("path") == self._path(profile_id):
                    profiles.append(profile_id)
        return sorted(set(profiles))

    def read(self, profile_id):
        path = self._path(profile_id)
        result = self.request("GET", self._contents(path) + self._ref(), missing_ok=True)
        if result is None:
            return None, None
        if (not isinstance(result, dict) or result.get("type") != "file" or result.get("path") != path or
                result.get("encoding") != "base64" or type(result.get("size")) is not int or
                not 0 <= result["size"] <= MAX_SYNC_BYTES or
                not isinstance(result.get("sha"), str) or not SHA.fullmatch(result["sha"]) or
                not isinstance(result.get("content"), str)):
            raise ContextError("Remote profile is not a supported small JSON file.")
        try:
            raw = base64.b64decode("".join(result["content"].splitlines()), validate=True)
            if len(raw) != result["size"] or blob_sha(raw) != result["sha"]:
                raise ContextError("Remote profile content does not match its Git blob.")
            profile = validate_profile(json.loads(raw))
            if profile["profile_id"] != profile_id:
                raise ContextError("Remote profile ID does not match its filename.")
        except ContextError:
            raise
        except (ValueError, UnicodeError, TypeError, RecursionError, OverflowError):
            raise ContextError("Remote profile is invalid. No local profile was changed.") from None
        return profile, result["sha"]

    def write(self, profile, expected_sha):
        validate_profile(profile)
        raw = encode(profile)
        if len(raw) > MAX_SYNC_BYTES:
            raise ContextError("Profile exceeds the 750 KiB GitHub synchronization limit.")
        if self._destination() != self.identity:
            raise ContextError("Repository identity or default branch changed. No upload was attempted.")
        body = {"message": "Update Context Foundry profile",
                "content": base64.b64encode(raw).decode("ascii"), "branch": self.identity["branch"]}
        if expected_sha is not None:
            body["sha"] = expected_sha
        result = self.request("PUT", self._contents(self._path(profile["profile_id"])), body)
        if not isinstance(result, dict) or not isinstance(result.get("content"), dict) or result["content"].get("sha") != blob_sha(raw):
            raise ContextError("Could not verify GitHub write result. Inspect status before retrying.")
        return result["content"]["sha"]


def _state_path(store, profile_id):
    store.path(profile_id)
    path = store.directory / (profile_id + ".github-sync")
    if path.is_symlink():
        raise ContextError("Synchronization state cannot be a symlink.")
    return path


def _read_state(store, profile_id, identity):
    path = _state_path(store, profile_id)
    try:
        with path.open("rb") as handle:
            raw = handle.read(4097)
    except FileNotFoundError:
        return None
    try:
        if len(raw) > 4096:
            raise ValueError()
        state = json.loads(raw)
        if (not isinstance(state, dict) or set(state) != {"repo", "repo_id", "branch", "digest", "sha"} or
                type(state["repo_id"]) is not int or not isinstance(state["digest"], str) or
                not DIGEST.fullmatch(state["digest"]) or not isinstance(state["sha"], str) or
                not SHA.fullmatch(state["sha"])):
            raise ValueError()
    except (ValueError, TypeError, UnicodeError, RecursionError):
        raise ContextError("Invalid local synchronization state. Preserve it and inspect manually.") from None
    if any(state[k] != v for k, v in identity.items()):
        raise ContextError("Profile is bound to another repository or branch. Use a separate external store.")
    return state


def _save_state(store, profile_id, identity, profile, sha):
    path = _state_path(store, profile_id)
    state = {**identity, "digest": digest(profile), "sha": sha}
    fd, temporary = tempfile.mkstemp(prefix=".sync-pending-", dir=store.directory)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(json.dumps(state, sort_keys=True).encode("utf-8"))
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def classify(local, remote, state):
    left, right = digest(local), digest(remote)
    if state is not None and (left is None or right is None):
        return "conflict"  # Never resurrect a missing/deleted side automatically.
    if left == right:
        return "empty" if left is None else "in-sync"
    if state is None:
        if left is None:
            return "remote-only"
        if right is None:
            return "local-only"
        return "conflict"
    if left == state["digest"]:
        return "remote-ahead"
    if right == state["digest"]:
        return "local-ahead"
    return "conflict"


def sync(store, profile_id, github, action, apply=False, confirm_history=False):
    """Per-profile sync; no merge, force overwrite or network on ordinary local commands."""
    if action not in {"status", "pull", "push"}:
        raise ContextError("Unknown synchronization operation.")
    if apply and action == "status":
        raise ContextError("Status is read-only.")
    if confirm_history and (action != "push" or not apply):
        raise ContextError("History confirmation is only for an applied push.")
    if action == "push" and apply and not confirm_history:
        raise ContextError("Push requires --confirm-history. " + HISTORY_WARNING)
    with store.lock(profile_id):
        path = store.path(profile_id)
        local = store.load(profile_id) if path.exists() else None
        state = _read_state(store, profile_id, github.identity)
        remote, sha = github.read(profile_id)
        status = classify(local, remote, state)
        output = {"profile_id": profile_id, "repository": github.identity["repo"],
                  "branch": github.identity["branch"], "status": status,
                  "local_revision": local["revision"] if local else None,
                  "remote_revision": remote["revision"] if remote else None,
                  "applied": False, "history_warning": HISTORY_WARNING}
        if action == "status" or not apply:
            return output
        if action == "pull":
            if status not in {"remote-only", "remote-ahead", "in-sync"}:
                raise ContextError(f"Pull refused ({status}). No local data was overwritten; inspect status.")
            if status != "in-sync":
                store._write(remote)
            _save_state(store, profile_id, github.identity, remote, sha)
        else:
            if status not in {"local-only", "local-ahead", "in-sync"}:
                raise ContextError(f"Push refused ({status}). No remote data was overwritten; inspect status.")
            if status != "in-sync":
                sha = github.write(local, sha)
            _save_state(store, profile_id, github.identity, local, sha)
        return {**output, "applied": True, "status_after": "in-sync"}
