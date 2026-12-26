# Development setup

Local environment, Dev Container behavior, and lint/format tooling.

## Development environment

```bash
# Clone repository
git clone https://github.com/temeteke/pyscraper.git
cd pyscraper

# Install dependencies for console, HLS, and all backend tests
pip install -e ".[console,selenium,playwright,curl-cffi,hls]"
pip install pytest==9.2.0 pytest-cov==7.1.0 pytest-mock==3.17.0 pre-commit==4.7.0

# Run tests
pytest tests/
```

## Dev Container user

The Dev Container runs as `vscode`, including VS Code terminals and lifecycle
commands. On Linux, `updateRemoteUserUID` matches the user's UID/GID to the
local user when the container is created. Python dependencies are installed
with `python -m pip install --user` under `/home/vscode/.local`, which remains
writable by that user. No virtual environment is created in the container.

After changing these settings, run **Dev Containers: Rebuild Container** in
VS Code. Verify that `whoami` prints `vscode` and `id -u` is nonzero; on Linux,
compare the UID with `id -u` run on the host.

See the [Dev Containers non-root user documentation](https://code.visualstudio.com/remote/advancedcontainers/add-nonroot-user)
for platform-specific bind-mount behavior.

## Recommended tools

Linting and formatting are handled by ruff (see `pyproject.toml` and
`.pre-commit-config.yaml`). Run the install once after cloning (inside
the devcontainer, where `pre-commit` is available) to enable the commit
hook:

```bash
# One-time: install git hooks (ruff --fix, ruff-format, check-doc-links)
pre-commit install
```

After that every commit runs the hooks: ruff checks changed files, while
the Markdown link check scans tracked and untracked non-ignored Markdown
(including drafts). To run them across the whole tree (as CI does), or to use
the tools directly:

```bash
# Run all hooks over every file
pre-commit run --all-files

# Run the linter / formatter directly
ruff check .
ruff format .
```

CI runs `pre-commit run --all-files` in a dedicated lint job, so a tree
that is not clean fails the build. `tests/testdata/` is excluded from
the whitespace/EOF hooks because it holds binary fixtures.

See [Architecture](architecture.md) for module responsibilities and
[Testing](testing.md) for the test workflow.
