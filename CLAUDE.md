# LTBridge

LTBridge is a general-purpose translation service. Its API is compatible with LibreTranslate.
It sits in front of an OpenAI-compatible engine. The backend is Python (`backend/src/ltbridge`).
The page is in `frontend/`.

## Rules of the owner

- No code for one language, model or client. No word list of a language. A property of a script or of
  Unicode is fine when it covers all scripts that have it.
- LTBridge returns what the model answered. It does not correct a model. It removes only an echo of
  its own request, a `<think>` block, a code fence around the answer and formatting tags that the model
  added. The join puts a missing space between two parts. `--copy-source-style` is off by default. A new
  rule of this kind needs the owner's yes.
- When the code is not sure, it keeps the text. Lost text is the worst fault.
- The system prompt, the JSON shapes and the statistics headers do not change without the owner's yes.
- The repository is public. No host names, client names, people or real product texts. Use made-up texts.
- Keep the code simple and fast.

## Tests

- Tests run in WSL only. Never run `uv` on Windows.
- The full suite: `python scripts/run_suite.py`. It runs in WSL and can take more than 10 minutes.
  A skipped test is a fault.
- Lint and types, in WSL: `uv run ruff check . && uv run mypy backend`.
- The page: `npx --yes pnpm@12.28.0 --dir frontend/web test`.

## Ask the graph first

For a question about where something is or what uses it, ask the graph before a wide search.
Run these in the repository root:

- `graphify query "<question>"`
- `graphify explain "<name>"`
- `graphify path "A" "B"`
- `graphify affected "<name>"` shows what a change of the name can reach.

Then read the files that the answer names. The graph shows the state of the last release, so the files
decide. The release step refreshes the graph (`.claude/commands/release.md`).
