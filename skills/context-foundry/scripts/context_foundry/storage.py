"""Private JSON storage with exclusive writes and atomic replacement."""

import contextlib
import json
import os
from pathlib import Path
import tempfile

from .core import ContextError, identifier, validate_profile

MAX_BYTES = 5 * 1024 * 1024


def default_store():
    if os.name == "nt":
        return Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local")) / "context-foundry"
    if os.environ.get("XDG_STATE_HOME"):
        return Path(os.environ["XDG_STATE_HOME"]) / "context-foundry"
    import sys
    if sys.platform == "darwin":
        return Path.home() / "Library/Application Support/context-foundry"
    return Path.home() / ".local/state/context-foundry"


class Store:
    def __init__(self, root):
        self.root = Path(root).expanduser().resolve()
        for parent in (self.root, *self.root.parents):
            if (parent / ".git").exists():
                raise ContextError("Personal data cannot be stored inside a Git checkout. Choose an external --store directory.")
        self.directory = self.root / "profiles"
        if self.directory.is_symlink():
            raise ContextError("The profiles directory cannot be a symlink.")

    def path(self, profile_id):
        identifier(profile_id)
        path = self.directory / f"{profile_id}.json"
        if path.is_symlink():
            raise ContextError("Profile files cannot be symlinks.")
        return path

    def load(self, profile_id):
        path = self.path(profile_id)
        try:
            with path.open("rb") as handle:
                raw = handle.read(MAX_BYTES + 1)
            if len(raw) > MAX_BYTES:
                raise ContextError("Profile exceeds the 5 MiB size limit.")
            result = validate_profile(json.loads(raw))
            if result["profile_id"] != profile_id:
                raise ContextError("Profile ID does not match its filename.")
            return result
        except FileNotFoundError:
            raise ContextError("Profile does not exist. Run init first.") from None
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise ContextError("Profile contains invalid JSON; original file has not been modified.") from None

    @contextlib.contextmanager
    def lock(self, profile_id):
        self.path(profile_id)
        self.root.mkdir(parents=True, mode=0o700, exist_ok=True)
        self.directory.mkdir(parents=True, mode=0o700, exist_ok=True)
        lock = self.directory / f"{profile_id}.lock"
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            raise ContextError("Profile is locked. Check for an active writer; remove an abandoned .lock only after confirming it stopped.") from None
        try:
            with os.fdopen(fd, "w") as handle:
                handle.write(str(os.getpid()))
            yield
        finally:
            lock.unlink(missing_ok=True)

    def _write(self, profile):
        validate_profile(profile)
        encoded = (json.dumps(profile, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode()
        if len(encoded) > MAX_BYTES:
            raise ContextError("Profile exceeds the 5 MiB size limit; nothing was written.")
        path = self.path(profile["profile_id"])
        fd, temporary = tempfile.mkstemp(prefix=".pending-", dir=self.directory)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(encoded)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, path)
        finally:
            Path(temporary).unlink(missing_ok=True)

    def create(self, profile):
        with self.lock(profile["profile_id"]):
            if self.path(profile["profile_id"]).exists():
                raise ContextError("Profile already exists; use a different ID or update it.")
            self._write(profile)
        return profile

    def update(self, profile_id, operation, expected_revision=None):
        with self.lock(profile_id):
            profile = self.load(profile_id)
            if expected_revision is not None and profile["revision"] != expected_revision:
                raise ContextError("Revision conflict. Reload the profile before retrying.")
            result = operation(profile)
            profile["revision"] += 1
            self._write(profile)
        return profile, result
