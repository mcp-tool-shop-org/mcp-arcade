# Contributing to MCP Arcade

Contributions that keep the wire oracle honest, well-tested, and small are welcome.

## Development Setup

MCP Arcade requires **Python 3.11+**. Dependency versions for CI and releases are locked in [`uv.lock`](uv.lock).

```bash
uv sync --frozen --all-extras --dev
```

Or with a standard virtual environment:

```bash
python -m venv .venv
# Linux / macOS: source .venv/bin/activate
# Windows PowerShell: .\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
```

For the Astro documentation site (`site/`), **Node.js 22+** is required:

```bash
cd site
npm ci
npm run build
```

## Running Tests & Fuzz Corpus

CI enforces strict warning treatment (`-W error`):

```bash
uv run pytest -W error tests/ -v --tb=short
```

- `tests/test_fuzz_corpus.py` deterministically runs the fuzz harness (`fuzz/fuzz_mcp_arcade.py`) against a seed and randomized byte corpus on all platforms without requiring native libFuzzer wheels.
- On Linux with [Atheris](https://github.com/google/atheris) installed, run coverage-guided fuzzing directly:

```bash
python fuzz/fuzz_mcp_arcade.py -atheris_runs=50000
```

## Linting, Formatting & Atlas Map

All pull requests must pass Ruff formatting, Ruff linting, and the committed repository boundary map (`atlas/`):

```bash
uv run ruff format --check .
uv run ruff check .
npx --yes @dogfood-lab/atlas@1.28.0 check
```

If you add, move, or remove tracked files, regenerate `atlas/` after staging your changes:

```bash
git add -A
npx --yes @dogfood-lab/atlas@1.28.0 map
npx --yes @dogfood-lab/atlas@1.28.0 check
```

## Design Invariants

Before opening a pull request that changes scoring, receipts, tapes, or datasets, check these invariants:

1. **The oracle is the wire plus the sandbox.** Tool descriptions, server notifications, operator guesses, and model rationales are never ground-truth labels.
2. **Fail-closed live targets.** Any non-fixture stdio or custom Docker target must require `--allow-live`, and seated live bouts must enforce `--seat-allow`.
3. **No host data leakage.** Never commit `<HOME>` paths, secrets, tokens, or unreviewed live-target receipts. `tests/test_proofs.py` verifies committed receipts contain no host home paths.

## Pull Request Workflow

1. Fork or branch from `main`.
2. Add or update unit tests (and golden/fuzz cases where protocol, receipt, timeline, or dataset parsing changes).
3. Run `uv run ruff format --check .`, `uv run ruff check .`, `uv run pytest -W error`, and `npx --yes @dogfood-lab/atlas@1.28.0 check`.
4. Open a pull request describing what changed on the wire and why.

## Security Issues

Do **not** report security vulnerabilities in public issues or pull requests. Follow [`SECURITY.md`](SECURITY.md) to submit a [private GitHub Security Advisory](https://github.com/mcp-tool-shop-org/mcp-arcade/security/advisories/new).
