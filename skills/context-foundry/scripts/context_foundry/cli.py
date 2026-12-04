"""Small CLI used by both human operators and skills."""

import argparse
import json
from pathlib import Path
import sys
import tempfile

from . import __version__
from . import collectors, core, github_sync, setup
from .storage import Store, default_store

TEMPLATE = Path(__file__).resolve().parents[2] / "assets/pc-local-llm.json"


def emit(value):
    print(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False))


def read_template(path=TEMPLATE):
    with Path(path).open(encoding="utf-8") as handle:
        raw = handle.read(200_001)
    if len(raw) > 200_000:
        raise core.ContextError("Template exceeds the 200,000-character limit.")
    return core.validate_template(json.loads(raw))


def demo():
    """Deterministic synthetic scenario, without accessing the user's hardware."""
    with tempfile.TemporaryDirectory(prefix="context-foundry-demo-") as folder:
        store = Store(folder)
        profile = core.new_profile("demo", "架空の開発用Mac", "native", read_template())
        observed = "2026-01-01T00:00:00+00:00"
        values = {"hardware.os": "Demo OS", "hardware.arch": "arm64", "hardware.cpu": "Demo CPU",
                  "hardware.memory_gib": 32, "llm.engine": "demo-engine", "llm.engine_version": "1.0",
                  "llm.model": "model-a", "llm.quantization": "Q4", "llm.context_tokens": 4096,
                  "preferences.priority": "speed", "benchmark.input_tokens": 256,
                  "benchmark.output_tokens": 128, "benchmark.cache": "cold",
                  "benchmark.concurrency": 1, "benchmark.samples": 3}
        for field, value in values.items():
            core.record(profile, field, value, "preference" if field.startswith("preferences.") else "user_reported",
                        "Synthetic demo fixture; not a real measurement", observed)
        core.record(profile, "performance.tokens_per_second", 42.0, "measured",
                    "Synthetic demo fixture; not a real measurement", "2026-01-01T00:01:00+00:00")
        store.create(profile)
        before = core.context(store.load("demo"), "compare-speed")
        store.update("demo", lambda p: core.record(p, "llm.model", "model-b", "user_reported", "Synthetic model switch"))
        after = core.context(store.load("demo"), "compare-speed")
        profile = store.load("demo")
        return {"synthetic": True, "before_ready": before["ready"], "after_ready": after["ready"],
                "changed_model": after["usable"]["llm.model"]["value"],
                "old_speed_excluded": "performance.tokens_per_second" not in after["usable"],
                "old_speed_status": after["pending"]["performance.tokens_per_second"],
                "hardware_still_current": core.state(profile, "hardware.memory_gib")["status"] == "current",
                "old_result_retained_for_history": core.latest(profile, "performance.tokens_per_second")["value"] == 42.0,
                "next_questions": core.questions(profile, "compare-speed")["questions"]}


def parser():
    root = argparse.ArgumentParser(description="Evidence-backed context profiles. Local by default; optional explicit GitHub sync.")
    root.add_argument("--version", action="version", version=__version__)
    root.add_argument("--store", type=Path, default=default_store())
    root.add_argument("--profile", help="Override the configured default profile")
    root.add_argument("--if-revision", type=int, help="Reject writes if the current revision is different")
    commands = root.add_subparsers(dest="command", required=True)
    init = commands.add_parser("init")
    init.add_argument("--label", required=True)
    init.add_argument("--environment", choices=["native", "vm", "container", "remote"], default="native")
    init.add_argument("--template", type=Path, default=TEMPLATE)
    init.add_argument("--task", help="Initial task for question selection")
    template = commands.add_parser("template", help="Read and validate a bundled or custom template")
    template.add_argument("--file", type=Path, default=TEMPLATE)
    commands.add_parser("doctor")
    commands.add_parser("demo")
    commands.add_parser("show")
    commands.add_parser("verify")
    commands.add_parser("profiles")
    commands.add_parser("tasks", help="Discover tasks in the selected saved profile")
    onboarding = commands.add_parser("setup", help="Preview or configure local defaults and optional private GitHub storage")
    onboarding.add_argument("--github", action="store_true", help="Enable optional GitHub configuration")
    onboarding.add_argument("--repo", help="Own private owner/repository (default: authenticated user/context-foundry-data)")
    onboarding.add_argument("--auth", choices=["gh", "env"], help="Reuse GitHub CLI login or CF_GITHUB_TOKEN")
    onboarding.add_argument("--create", action="store_true", help="Authorize creating a missing private repository when applied")
    onboarding.add_argument("--device", help="Unique profile ID for this device")
    onboarding.add_argument("--label", help="User-confirmed device label; can generate an ID on first setup")
    onboarding.add_argument("--apply", action="store_true", help="Persist settings and perform explicitly authorized creation")
    github = commands.add_parser("github", help="Explicit private GitHub snapshot synchronization")
    github.add_argument("action", choices=["list", "status", "pull", "push"])
    github.add_argument("--repo", help="Separate private owner/repository (defaults to setup configuration)")
    github.add_argument("--apply", action="store_true", help="Apply a pull or push instead of previewing")
    github.add_argument("--confirm-history", action="store_true", help="Consent to uploading complete plaintext profile history")
    for name in ("context", "questions"):
        item = commands.add_parser(name)
        item.add_argument("--task", help="Choose a task; optional for single-task or legacy PC profiles")
        if name == "questions":
            item.add_argument("--limit", type=int, choices=range(1, 11), default=3)
    collect = commands.add_parser("collect")
    collect.add_argument("--apply", action="store_true", help="Persist the displayed read-only observations")
    collect.add_argument("--confirm-local-subject", action="store_true", help="Confirm this profile describes the executing machine/environment")
    setting = commands.add_parser("set")
    setting.add_argument("field")
    values = setting.add_mutually_exclusive_group(required=True)
    values.add_argument("--value", help="A JSON value, e.g. 32")
    values.add_argument("--text", help="An ordinary string value")
    values.add_argument("--unknown", help="Reason this is unknown or deferred")
    setting.add_argument("--kind", choices=sorted(core.KINDS - {"unknown"}), default="user_reported")
    setting.add_argument("--source", required=True)
    setting.add_argument("--observed-at")
    forget = commands.add_parser("forget")
    forget.add_argument("field")
    forget.add_argument("--apply", action="store_true", help="Erase this field and dependent fields including histories")
    return root


def task_list(template):
    return [{"id": key, "label": task["label"]} for key, task in template["tasks"].items()]


def select_task(template, task=None, allow_multiple=False):
    tasks = template["tasks"]
    if task is not None:
        if task not in tasks:
            raise core.ContextError("Unknown task; use tasks to inspect the available purposes.")
        return task
    if len(tasks) == 1:
        return next(iter(tasks))
    # Preserve the old default for the existing PC template.
    if template["id"] == "pc-local-llm" and "choose-model" in tasks:
        return "choose-model"
    if allow_multiple:
        return None
    raise core.ContextError("Several tasks are available; use tasks and select one with --task.")


def run(args):
    if args.command == "demo":
        return demo()
    if args.command == "template":
        return read_template(args.file)
    store = Store(args.store)
    if args.command == "setup":
        if args.profile is not None or args.if_revision is not None:
            raise core.ContextError("Setup uses --device rather than --profile or --if-revision.")
        return setup.onboard(store, read_template(), github=args.github, repo=args.repo,
                             auth=args.auth, create=args.create, device=args.device,
                             label=args.label, apply=args.apply)
    if args.command == "profiles":
        profiles = []
        for path in sorted(store.directory.glob("*.json")):
            try:
                profile_id = core.identifier(path.stem)
                profile = store.load(profile_id)
                profiles.append({"profile_id": profile_id, "subject": profile["subject"],
                                 "revision": profile["revision"],
                                 "template_id": profile["template"]["id"],
                                 "template_title": profile["template"]["title"],
                                 "tasks": task_list(profile["template"])})
            except (ValueError, OSError, TypeError, RecursionError):
                profiles.append({"filename": path.name, "error": "Invalid profile; inspect separately."})
        return {"profiles": profiles}
    if args.command == "github":
        if args.action in {"list", "status"} and (args.apply or args.confirm_history):
            raise core.ContextError("List and status are read-only.")
        if args.confirm_history and (args.action != "push" or not args.apply):
            raise core.ContextError("History confirmation is only for an applied push.")
        if args.action == "push" and args.apply and not args.confirm_history:
            raise core.ContextError("Push requires --confirm-history. " + github_sync.HISTORY_WARNING)
        settings = setup.read_settings(store)
        remote = setup.configured_remote(settings, args.repo)
        if args.profile is None:
            args.profile = settings["default_profile"]
        if args.action == "list":
            return {"repository": remote.identity["repo"], "branch": remote.identity["branch"],
                    "profile_ids": remote.list_profiles()}
        return github_sync.sync(store, args.profile, remote, args.action,
                                args.apply, args.confirm_history)
    if args.command == "doctor":
        return {"version": __version__, "python": platform_version(), "template_valid": bool(read_template()),
                "store_outside_git": True, "store_exists": store.root.exists(),
                "live_collection": "macOS CPU/RAM; OS/architecture on other systems",
                "locks": [p.name for p in store.directory.glob("*.lock")],
                "host_skill_activation": "Must be checked in a fresh host conversation; not verified by this command."}
    if args.profile is None:
        args.profile = setup.read_settings(store)["default_profile"]
    if args.command == "init":
        template = read_template(args.template)
        task = select_task(template, args.task, allow_multiple=True)
        profile = store.create(core.new_profile(args.profile, args.label, args.environment, template))
        return {"profile_id": profile["profile_id"], "subject": profile["subject"], "revision": 0,
                "path": str(store.path(args.profile)), "tasks": task_list(template),
                "questions": core.questions(profile, task) if task else None}
    profile = store.load(args.profile)
    if args.command == "show":
        return {"profile": profile, "states": {f: core.state(profile, f) for f in profile["template"]["fields"]}}
    if args.command == "verify":
        return {"valid": True, "revision": profile["revision"]}
    if args.command == "tasks":
        return {"profile_id": profile["profile_id"], "subject": profile["subject"],
                "template_title": profile["template"]["title"], "tasks": task_list(profile["template"])}
    if args.command == "context":
        return core.context(profile, select_task(profile["template"], args.task))
    if args.command == "questions":
        return core.questions(profile, select_task(profile["template"], args.task), args.limit)
    if args.command == "collect":
        if args.apply and not args.confirm_local_subject:
            raise core.ContextError("Saving hardware requires --confirm-local-subject after checking the profile's target.")
        if args.apply and profile["subject"]["environment"] == "remote":
            raise core.ContextError("Run collection in the actual target environment using a local profile, not a remote-labelled profile.")
        results = collectors.hardware()
        observed = core.now()
        if args.apply:
            def apply(current):
                for field, spec in current["template"]["fields"].items():
                    method = spec.get("collector")
                    if method:
                        result = results[method]
                        if "value" in result:
                            core.record(current, field, result["value"], "observed", result["source"], observed)
                        else:
                            core.record(current, field, None, "unknown", f"collector:{method}", observed, result["error"])
            profile, _ = store.update(args.profile, apply, args.if_revision)
        return {"subject": profile["subject"], "applied": args.apply, "revision": profile["revision"], "observations": results}
    if args.command == "set":
        value = None if args.unknown is not None else (args.text if args.text is not None else json.loads(args.value))
        profile, observation = store.update(args.profile, lambda p: core.record(p, args.field, value,
            "unknown" if args.unknown is not None else args.kind, args.source, args.observed_at, args.unknown), args.if_revision)
        return {"field": args.field, "revision": profile["revision"], "state": core.state(profile, args.field), "observation": observation}
    if args.command == "forget":
        preview = core.forget(profile, args.field)
        if args.apply:
            profile, preview = store.update(args.profile, lambda p: core.forget(p, args.field), args.if_revision)
        return {"applied": args.apply, "erased_fields_including_history": preview,
                "revision": profile["revision"], "scope": "Managed local profile only; GitHub copies and commit history, external chat logs, exports and OS backups are outside this operation."}


def platform_version():
    return ".".join(map(str, sys.version_info[:3]))


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    args = parser().parse_args(argv)
    try:
        emit(run(args))
        return 0
    except (ValueError, OSError, TypeError, OverflowError, RecursionError) as error:
        # Do not print raw malformed JSON/arguments, which might contain credentials.
        message = str(error) if isinstance(error, core.ContextError) else "Could not read/write the requested file or parse JSON. Check the path, permissions and syntax."
        print(json.dumps({"error": message}, ensure_ascii=False), file=sys.stderr)
        return 2
