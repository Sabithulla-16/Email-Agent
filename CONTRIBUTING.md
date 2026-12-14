# Contributing to Email Agent

Thank you for contributing to Email Agent!

## Local Setup

1. Install Python 3.12+ and [`uv`](https://docs.astral.sh/uv/).
2. Create the virtual environment and install dev dependencies:
   ```bash
   uv venv --python 3.12
   uv pip install -e ".[dev]"
   ```
3. Copy `.env.example` to `.env` and fill in local development values.

## Quality Checks (Required Before PR)

```bash
uv run ruff check .
uv run ruff format --check .
uv run mypy app/
uv run pytest -v
```

## Pull Request Workflow

1. Branch from `main` using a descriptive name (`feat/...`, `fix/...`, `docs/...`).
2. Keep changes focused and include unit tests for any new behavior or bug fix.
3. Never commit secrets, `.env` files, or PII.
4. Ensure all CI checks (`Lint, Type Check & Test`, `CodeQL`, `Gitleaks`) pass before requesting review.
