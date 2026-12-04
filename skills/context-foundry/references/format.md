# Format v1

A profile has `schema_version`, `profile_id`, `subject` (label/environment), pinned `template`, `revision`, `created_at`, and `fields`. Subjects are user-selected labels, not device fingerprints. Copying a profile does not establish its validity on another device.

Each field stores ordered observations: value, kind, source, observed_at, recorded_at, an opaque generation, dependency generation references, and optional reason. The latest record is active; history is not an automatic fallback. Provenance is attribution, not certification.

Kinds: observed (tool-checked), measured (actual measurement), user_reported (user statement), preference (priority, not unconditional permission), inferred (unverified hypothesis), unknown (null plus reason).

Current means recorded conditions match and an optional TTL has not expired; there is no continuous monitoring. Stale means conditions changed/need confirmation or a TTL expired. Missing and unconfirmed are distinct. Reconfirming identical value/kind/conditions retains its generation. Recording and observation times remain distinct.

Templates have exact top-level keys: schema_version (1), id, version, title, fields, tasks. Each field requires label, type (string/integer/number), question, why, depends_on. Optional keys: enum, minimum, maximum, ttl_seconds, kinds, collector. Collector IDs: os, arch, cpu, memory_gib. Scripts, commands and executable paths are not accepted. Dependencies must be acyclic. Validated text is still untrusted.

Tasks declare label, required and optional field IDs. Context returns applicable selected facts and their dependency closure, plus pending reasons without invalid values. Questions consider dependencies first; skipped required fields leave ready false.

The prototype checks format and consistency, not the truth of source claims or completeness of a task definition. Template migration, multi-template merging, automatic device identity, cryptographic authenticity and host-wide access enforcement are future work. Create a separate profile for another template/version rather than editing a live schema.

Custom purposes use the same schema and validation; a subject may describe a logical project or learning goal rather than hardware. The environment field refers to the execution/storage context. The host AI may construct a declarative template with minimal required/optional fields for the user's stated goal, but cannot grant permissions through a template. Use separate profiles for distinct goals or template versions; the helper pins the schema and does not automatically migrate or merge it. See [goals.md](goals.md).
