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
