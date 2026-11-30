# Contributing

Small, focused changes are easiest to review.

## Setup

Dependencies are locked in `uv.lock`. With [uv](https://docs.astral.sh/uv/):

```sh
uv sync --frozen --extra dev
```

Without uv:

```sh
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

## Checks (the same ones CI runs)

```sh
uv run ruff check .
uv run mypy
uv run pytest -q
uv run python examples/demo.py > /dev/null
```

Tests must not need network access, accounts or API keys, and must not touch
anything outside `tmp_path`.

## Ground rules

- Path confinement is the core security property. Any change that touches
  `paths.py` or file discovery in `index.py` needs a test in
  `tests/test_confinement.py` that tries to escape the root.
- Keep the dependency list short. The only runtime dependency is `mcp`.
- PDF support and semantic search are on the roadmap, not in scope for fixes.
- If you change `pyproject.toml` dependencies, run `uv lock` and commit `uv.lock`.
- Do not commit real notes, absolute paths from your machine or secrets.
