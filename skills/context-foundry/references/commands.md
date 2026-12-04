# CLI operations

Run `python3 /absolute/path/to/this/skill/scripts/context.py`. Below, CLI stands for that absolute path. Global options precede subcommands. Use argv arrays in scripts; never interpolate user values into shell code.

All outputs are JSON. Success exits 0, input/storage failure exits 2. A successful read can have `ready: false`.

```sh
python3 CLI doctor
python3 CLI demo
python3 CLI template
python3 CLI --profile my-mac init --label "My work Mac" --environment native
python3 CLI --profile my-mac collect
python3 CLI --profile my-mac collect --apply --confirm-local-subject
python3 CLI --profile my-mac questions --task choose-model --limit 3
python3 CLI --profile my-mac set llm.engine --text ollama --source "User confirmed"
python3 CLI --profile my-mac set preferences.priority --text speed --kind preference --source "User priority for this profile"
python3 CLI --profile my-mac set llm.quantization --unknown "Not known yet" --source "User response"
python3 CLI --profile my-mac context --task speed-up
python3 CLI --profile my-mac show
python3 CLI --profile my-mac verify
python3 CLI --profile my-mac forget llm.model
python3 CLI --profile my-mac forget llm.model --apply
```

Use `--value 32` for numbers and `--text …` for strings. `observed` and `measured` require `--observed-at` with a timezone, e.g. `2026-01-01T12:00:00+09:00`. Record conditions before dependent results. Historical measurements require matching historical conditions; put a historical experiment in a separate profile rather than attaching it to today's setup.

`performance.tokens_per_second` is median generation throughput. Conditions include engine/version, model, quantization, context length, hardware, input/output lengths, cache, concurrency and sample count. The helper does not benchmark or independently certify sources.

For isolated trials supply `--store /absolute/path/outside/git` on every command. Defaults: macOS `~/Library/Application Support/context-foundry`; Linux `$XDG_STATE_HOME/context-foundry` or `~/.local/state/context-foundry`; Windows `%LOCALAPPDATA%/context-foundry`. No data is written by `demo` outside its automatically cleaned temporary directory.

`--if-revision N` rejects outdated writes. Atomic replacement keeps the original file when a write fails before replacement. Locks prevent overlapping writers; a crash may leave a lock. Confirm no writer is active before manually removing an abandoned lock. Never remove one on a timer.

Deletion previews transitively dependent fields, then erases their entire managed history on `--apply`, without backups. External copies/transcripts/OS backups are not erased. Uninstalling the skill preserves its data.

## Optional multi-device commands (v0.2.0)

See [GitHub sync](github-sync.md) for authentication, consent and recovery. Set CF_GITHUB_TOKEN securely outside the AI conversation. Ordinary local commands do not contact GitHub.

```sh
python3 CLI profiles
python3 CLI github list --repo OWNER/context-foundry-data
python3 CLI --profile my-mac github status --repo OWNER/context-foundry-data
python3 CLI --profile my-mac github push --repo OWNER/context-foundry-data
python3 CLI --profile my-mac github push --repo OWNER/context-foundry-data --apply --confirm-history
python3 CLI --profile my-windows github pull --repo OWNER/context-foundry-data
python3 CLI --profile my-windows github pull --repo OWNER/context-foundry-data --apply
```

Global options precede github. Apply only with consent. Fresh profiles can be imported without init. Existing differing profiles without a common base are conflicts. Forget affects only the local profile; even a subsequent push does not erase previous GitHub commits.

## Onboarding (optional)

```sh
python3 CLI setup --device my-mac --label "My Mac"
python3 CLI setup --device my-mac --label "My Mac" --apply
python3 CLI setup --github --auth gh --create --device my-mac --label "My Mac"
# Apply after user confirms the repository creation plan:
python3 CLI setup --github --auth gh --create --repo OWNER/context-foundry-data --device my-mac --label "My Mac" --apply
python3 CLI github list
python3 CLI context --task choose-model
```

Setup is local by default; GitHub configuration requires --github. --create is an explicit permission for creating a missing private repository only when applied. Initial GitHub apply requires the exact --repo from the preview. No profiles are uploaded by setup. The default profile and remote identity are stored in settings.json outside Git, never tokens. If an existing repository is configured, --repo is optional; explicit --profile still overrides the default. Do not use setup to claim machine identity. See [GitHub setup](github-sync.md).

## Custom goals and task discovery

Use [goals.md](goals.md). The AI authors a small JSON template if the bundled PC context is not relevant. Validate it with `template --file /external/path/template.json` before creating a profile with `--profile study init --label "Language study" --template /external/path/template.json`. `profiles` includes the template title/ID and task labels; `tasks` lists tasks for the selected profile. Single-task templates select that task automatically for context/questions. Existing pc-local-llm profiles retain choose-model as their default. Other multi-task templates require explicit --task. `init --task ID` can select the initial questions. Invalid tasks are rejected before initialization. This does not introduce a model API or automatic natural-language interpretation in the CLI.
