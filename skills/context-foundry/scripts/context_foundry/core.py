"""Declarative templates and condition-aware observations."""

import copy
import datetime as dt
import json
import math
import re
import uuid


class ContextError(ValueError):
    pass


KINDS = {"observed", "measured", "user_reported", "preference", "inferred", "unknown"}
IDENTIFIER = re.compile(r"^[a-z][a-z0-9_.-]{0,79}$")
SECRET = re.compile(r"(?:sk-(?:proj-)?[A-Za-z0-9_-]{20,}|gh[pousr]_[A-Za-z0-9]{20,}|-----BEGIN (?:[A-Z ]+)?PRIVATE KEY-----)")


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat()


def timestamp(value):
    try:
        parsed = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            raise ValueError("timezone missing")
        return parsed.astimezone(dt.timezone.utc)
    except (ValueError, TypeError, AttributeError):
        raise ContextError("Timestamp must be ISO 8601 with a timezone.") from None


def identifier(value):
    if not isinstance(value, str) or not IDENTIFIER.fullmatch(value):
        raise ContextError("Invalid identifier: use lowercase letters, digits, dot, dash or underscore.")
    return value


def text(value, name, limit=2000):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ContextError(f"{name} must be a nonempty string of at most {limit} characters.")
    if any(ord(c) < 32 and c not in "\n\t" for c in value):
        raise ContextError(f"{name} contains control characters.")
    if SECRET.search(value):
        raise ContextError("Potential credential or private key detected; remove it before recording.")
    return value


def finite_number(value):
    # Avoid converting huge JSON integers to floats (which can raise OverflowError).
    return (type(value) is int and abs(value) <= 10**100) or (type(value) is float and math.isfinite(value))


def validate_template(template):
    if not isinstance(template, dict) or set(template) != {"schema_version", "id", "version", "title", "fields", "tasks"}:
        raise ContextError("Template has missing or unsupported keys. Commands and scripts are not template fields.")
    if type(template["schema_version"]) is not int or template["schema_version"] != 1:
        raise ContextError("Unsupported template schema version.")
    identifier(template["id"])
    text(template["version"], "version", 40)
    text(template["title"], "title", 200)
    fields = template["fields"]
    if not isinstance(fields, dict) or not 1 <= len(fields) <= 100:
        raise ContextError("Template must have 1 to 100 fields.")
    for key, spec in fields.items():
        identifier(key)
        required = {"label", "type", "question", "why", "depends_on"}
        allowed = required | {"enum", "minimum", "maximum", "ttl_seconds", "collector", "kinds"}
        if not isinstance(spec, dict) or not required <= spec.keys() or spec.keys() - allowed:
            raise ContextError(f"Invalid field definition: {key}")
        for name in ("label", "question", "why"):
            text(spec[name], name)
        if not isinstance(spec["type"], str) or spec["type"] not in {"string", "integer", "number"}:
            raise ContextError(f"Unsupported type: {key}")
        deps = spec["depends_on"]
        if not isinstance(deps, list) or any(not isinstance(d, str) or d not in fields for d in deps) or len(deps) != len(set(deps)):
            raise ContextError(f"Unknown or duplicate dependency: {key}")
        if "collector" in spec and (not isinstance(spec["collector"], str) or spec["collector"] not in {"os", "arch", "cpu", "memory_gib"}):
            raise ContextError("Unknown collector. Only bundled read-only hardware collectors are permitted.")
        if "kinds" in spec and (not isinstance(spec["kinds"], list) or not spec["kinds"] or any(not isinstance(k, str) or k not in KINDS for k in spec["kinds"])):
            raise ContextError(f"Invalid kinds: {key}")
        for bound in ("minimum", "maximum", "ttl_seconds"):
            if bound in spec and not finite_number(spec[bound]):
                raise ContextError(f"Invalid numeric constraint: {key}")
        if spec.get("ttl_seconds", 1) <= 0 or spec.get("minimum", -math.inf) > spec.get("maximum", math.inf):
            raise ContextError(f"Invalid bounds: {key}")
        if "enum" in spec:
            if not isinstance(spec["enum"], list) or not spec["enum"]:
                raise ContextError(f"Invalid enum: {key}")
            for value in spec["enum"]:
                validate_value({k: v for k, v in spec.items() if k != "enum"}, value)
    visited, visiting = set(), set()

    def visit(key):
        if key in visiting:
            raise ContextError("Cyclic field dependencies are not supported.")
        if key in visited:
            return
        visiting.add(key)
        for dependency in fields[key]["depends_on"]:
            visit(dependency)
        visiting.remove(key)
        visited.add(key)
    for key in fields:
        visit(key)
    tasks = template["tasks"]
    if not isinstance(tasks, dict) or not tasks:
        raise ContextError("Template needs tasks.")
    for key, task in tasks.items():
        identifier(key)
        if not isinstance(task, dict) or set(task) != {"label", "required", "optional"}:
            raise ContextError(f"Invalid task: {key}")
        text(task["label"], "task label")
        for name in ("required", "optional"):
            if not isinstance(task[name], list) or any(not isinstance(x, str) or x not in fields for x in task[name]):
                raise ContextError(f"Unknown task field: {key}")
        selected = task["required"] + task["optional"]
        if len(selected) != len(set(selected)):
            raise ContextError(f"Duplicate task field: {key}")
    return template


def validate_value(spec, value):
    kind = spec["type"]
    if kind == "string":
        text(value, "value")
    elif not finite_number(value) or (kind == "integer" and type(value) is not int):
        raise ContextError("Value must match the field's numeric type and be finite (booleans are not numbers).")
    if "enum" in spec and value not in spec["enum"]:
        raise ContextError("Value is not one of the allowed choices.")
    if kind != "string" and not spec.get("minimum", -math.inf) <= value <= spec.get("maximum", math.inf):
        raise ContextError("Value is outside the allowed range.")


def new_profile(profile_id, label, environment, template):
    identifier(profile_id)
    text(label, "subject label", 200)
    if not isinstance(environment, str) or environment not in {"native", "vm", "container", "remote"}:
        raise ContextError("Unknown subject environment.")
    validate_template(template)
    return {"schema_version": 1, "profile_id": profile_id,
            "subject": {"label": label, "environment": environment},
            "template": copy.deepcopy(template), "revision": 0, "created_at": now(), "fields": {}}


def latest(profile, field):
    records = profile["fields"].get(field, [])
    return records[-1] if records else None


def state(profile, field, at=None, cache=None):
    at = at or dt.datetime.now(dt.timezone.utc)
    cache = cache if cache is not None else {}
    if field in cache:
        return cache[field]
    spec = profile["template"]["fields"][field]
    observation = latest(profile, field)
    result = {"status": "missing", "reasons": ["not recorded"]}
    if observation:
        reasons = []
        if observation["kind"] in {"unknown", "inferred"}:
            result = {"status": "unconfirmed", "reasons": [observation.get("reason") or "AI inference is not verified"]}
        else:
            ttl = spec.get("ttl_seconds")
            if ttl is not None and (at - timestamp(observation["observed_at"])).total_seconds() > ttl:
                reasons.append("confirmation expired")
            for dep in spec["depends_on"]:
                dependency = latest(profile, dep)
                if not dependency or dependency["generation"] != observation["dependencies"][dep]:
                    reasons.append(f"dependency changed: {dep}")
                elif state(profile, dep, at, cache)["status"] != "current":
                    reasons.append(f"dependency needs confirmation: {dep}")
            result = {"status": "stale" if reasons else "current", "reasons": reasons}
    cache[field] = result
    return result


def record(profile, field, value, kind, source, observed_at=None, reason=None):
    specs = profile["template"]["fields"]
    if field not in specs:
        raise ContextError("Unknown field.")
    spec = specs[field]
    if not isinstance(kind, str) or kind not in KINDS or (kind != "unknown" and kind not in spec.get("kinds", KINDS)):
        raise ContextError("Observation kind is not permitted for this field.")
    text(source, "source")
    if kind == "unknown":
        if value is not None:
            raise ContextError("Unknown observations must have a null value.")
        text(reason, "unknown reason")
    else:
        validate_value(spec, value)
        if reason is not None:
            text(reason, "reason")
    if kind in {"measured", "observed"} and observed_at is None:
        raise ContextError("Observed and measured values need their actual observation time.")
    observed_at = observed_at or now()
    if timestamp(observed_at) > dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=5):
        raise ContextError("Observation time cannot be in the future.")
    dependencies = {}
    for dep in spec["depends_on"]:
        previous = latest(profile, dep)
        dependencies[dep] = previous["generation"] if previous else None
        if kind == "measured" and state(profile, dep)["status"] != "current":
            raise ContextError(f"Confirm measurement conditions before recording: {dep}")
        if kind not in {"unknown", "inferred"} and previous and timestamp(previous["observed_at"]) > timestamp(observed_at):
            raise ContextError(f"Observation predates its recorded conditions: {dep}")
    previous = latest(profile, field)
    # Unchanged values can be re-confirmed without invalidating dependent results.
    same = previous and previous["value"] == value and previous["kind"] == kind and previous["dependencies"] == dependencies
    generation = previous["generation"] if same else uuid.uuid4().hex
    observation = {"value": value, "kind": kind, "source": source,
                   "observed_at": observed_at, "recorded_at": now(),
                   "generation": generation, "dependencies": dependencies, "reason": reason}
    profile["fields"].setdefault(field, []).append(observation)
    return observation


def forget(profile, field):
    if field not in profile["template"]["fields"]:
        raise ContextError("Unknown field.")
    removed = {field}
    while True:
        extra = {key for key, spec in profile["template"]["fields"].items() if set(spec["depends_on"]) & removed}
        if extra <= removed:
            break
        removed |= extra
    for key in removed:
        profile["fields"].pop(key, None)
    return sorted(removed)


def context(profile, task):
    tasks = profile["template"]["tasks"]
    if task not in tasks:
        raise ContextError("Unknown task; inspect the template for available tasks.")
    task_spec = tasks[task]
    usable, pending = {}, {}
    cache = {}
    required, selected, seen = set(), [], set()
    def include(field, is_required):
        if (field, is_required) in seen:
            return
        seen.add((field, is_required))
        if is_required:
            required.add(field)
        for dep in profile["template"]["fields"][field]["depends_on"]:
            include(dep, is_required)
        if field not in selected:
            selected.append(field)
    for field in task_spec["required"]:
        include(field, True)
    for field in task_spec["optional"]:
        include(field, False)
    for field in selected:
        status = state(profile, field, cache=cache)
        if status["status"] == "current":
            usable[field] = copy.deepcopy(latest(profile, field))
        else:
            pending[field] = {**status, "required": field in required}
    return {"profile_id": profile["profile_id"], "subject": profile["subject"], "task": task,
            "ready": not any(p["required"] for p in pending.values()),
            "usable": usable, "pending": pending}


def questions(profile, task, limit=3):
    result = context(profile, task)
    queue, visited = [], set()

    def add(field):
        if field in visited:
            return
        visited.add(field)
        if state(profile, field)["status"] == "current":
            return
        spec = profile["template"]["fields"][field]
        for dep in spec["depends_on"]:
            add(dep)
        observation = latest(profile, field)
        queue.append({"field": field, "question": spec["question"], "why": spec["why"],
                      "choices": spec.get("enum"), "collector": spec.get("collector"),
                      "deferred": bool(observation and observation["kind"] == "unknown"),
                      **state(profile, field)})
    for field in profile["template"]["tasks"][task]["required"]:
        add(field)
    return {"ready": result["ready"], "questions": [q for q in queue if not q["deferred"]][:limit],
            "deferred": [q for q in queue if q["deferred"]], "remaining": len(queue)}


def validate_profile(profile):
    required = {"schema_version", "profile_id", "subject", "template", "revision", "created_at", "fields"}
    if not isinstance(profile, dict) or set(profile) != required or type(profile["schema_version"]) is not int or profile["schema_version"] != 1:
        raise ContextError("Unsupported or malformed profile; original file has not been modified.")
    identifier(profile["profile_id"])
    subject = profile["subject"]
    if not isinstance(subject, dict) or set(subject) != {"label", "environment"}:
        raise ContextError("Malformed subject.")
    text(subject["label"], "subject label", 200)
    if not isinstance(subject["environment"], str) or subject["environment"] not in {"native", "vm", "container", "remote"}:
        raise ContextError("Unknown subject environment.")
    if type(profile["revision"]) is not int or profile["revision"] < 0:
        raise ContextError("Invalid revision.")
    latest_allowed = dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=5)
    if timestamp(profile["created_at"]) > latest_allowed:
        raise ContextError("Stored creation time cannot be in the future.")
    validate_template(profile["template"])
    specs = profile["template"]["fields"]
    if not isinstance(profile["fields"], dict) or profile["fields"].keys() - specs.keys():
        raise ContextError("Unknown stored fields.")
    for field, observations in profile["fields"].items():
        if not isinstance(observations, list) or not observations:
            raise ContextError("Invalid observations.")
        for observation in observations:
            keys = {"value", "kind", "source", "observed_at", "recorded_at", "generation", "dependencies", "reason"}
            if not isinstance(observation, dict) or set(observation) != keys:
                raise ContextError("Malformed observation.")
            kind = observation["kind"]
            if not isinstance(kind, str) or kind not in KINDS or (kind != "unknown" and kind not in specs[field].get("kinds", KINDS)):
                raise ContextError("Invalid observation kind.")
            if kind == "unknown":
                if observation["value"] is not None:
                    raise ContextError("Unknown value must be null.")
                text(observation["reason"], "unknown reason")
            else:
                validate_value(specs[field], observation["value"])
            text(observation["source"], "source")
            if observation["reason"] is not None:
                text(observation["reason"], "reason")
            observed = timestamp(observation["observed_at"])
            recorded = timestamp(observation["recorded_at"])
            if observed > latest_allowed or recorded > latest_allowed:
                raise ContextError("Stored observation/recording time cannot be in the future.")
            if observed > recorded + dt.timedelta(seconds=5):
                raise ContextError("Stored observation time cannot follow its recording time.")
            if not isinstance(observation["generation"], str) or not re.fullmatch(r"[a-f0-9]{32}", observation["generation"]):
                raise ContextError("Invalid generation.")
            deps = observation["dependencies"]
            if not isinstance(deps, dict) or set(deps) != set(specs[field]["depends_on"]):
                raise ContextError("Invalid dependency snapshot.")
            if any(v is not None and (not isinstance(v, str) or not re.fullmatch(r"[a-f0-9]{32}", v)) for v in deps.values()):
                raise ContextError("Invalid dependency generation.")
    # Disallow non-standard JSON numbers anywhere, including template extensions.
    try:
        json.dumps(profile, allow_nan=False)
    except ValueError:
        raise ContextError("Non-finite numbers are not allowed.") from None
    return profile
