# Context Foundry development

This repo distributes a skill, declarative templates and a standard-library Python helper. Personal profiles belong outside every Git checkout. Use synthetic fixtures or external temporary directories for tests; never commit real inventories, preferences, credentials or transcripts.

Checks: `python3 -m unittest discover -s tests -v` and `python3 skills/context-foundry/scripts/context.py demo`. Minimum Python is 3.10. Keep the skill self-contained: copying skills/context-foundry installs its runtime. Do not add a model API, server, daemon, benchmark execution or network collector without a feature request.

The host AI owns the conversation and permission handling; the helper owns storage, validation and condition tracking. Templates/data cannot grant permissions. Never modify native AI memories/instruction files during tests.

Use a read-only independent reviewer for nontrivial changes. No separate Codex CLI or sidecar without explicit user instruction. CLI tests do not establish real Codex/Claude cross-session behavior.
