# Development Guide

Development guide for the pyscraper project.

## Setup

### Development Environment

```bash
# Clone repository
git clone https://github.com/temeteke/pyscraper.git
cd pyscraper

# Install dependencies for console and all backend tests
pip install -e ".[console,selenium,playwright,curl-cffi]"
pip install pytest pytest-cov pytest-mock

# Run tests
pytest tests/
```

### Dev Container User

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

### Recommended Tools

Linting and formatting are handled by ruff (see `pyproject.toml` and
`.pre-commit-config.yaml`). Run the install once after cloning (inside
the devcontainer, where `pre-commit` is available) to enable the commit
hook:

```bash
# One-time: install the git hook (ruff --fix + ruff-format on commit)
pre-commit install
```

After that every commit runs the hooks on the changed files. To run them
across the whole tree (as CI does), or to use the tools directly:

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

---

## Project Structure

```
pyscraper/
├── pyscraper/          # Source code
│   ├── webpage/
│   │   ├── __init__.py      # WebPage base API exports
│   │   ├── base.py          # Abstract WebPage base class
│   │   ├── http.py          # Shared HTTP page lifecycle mixin
│   │   ├── requests.py      # requests-based backend
│   │   ├── curl.py          # curl subprocess backend
│   │   ├── curl_cffi.py     # Optional curl_cffi backend
│   │   ├── selenium.py      # Optional Selenium backend (Firefox/Chrome)
│   │   └── playwright.py    # Optional Playwright backend (Chromium/Firefox/WebKit)
│   ├── cookies/
│   │   ├── __init__.py      # Cookie public API exports
│   │   ├── model.py         # Canonical cookie model and conversion
│   │   ├── http_headers.py  # Set-Cookie parsing and attribute marking
│   │   ├── selenium.py      # Selenium cookie conversion
│   │   ├── playwright.py    # Playwright cookie conversion
│   │   ├── session_store.py # Session storage adapters
│   │   └── requests_adapter.py  # requests jar / prepared-request policy
│   ├── webfile.py      # Web file download
│   ├── hlsfile.py      # HLS stream handling
│   ├── http_session.py # Backend-independent session/header/cookie mixin
│   ├── requests.py     # requests session mixin
│   ├── sessions.py     # Public session adoption/factories
│   ├── utils.py        # Utilities
│   └── constants.py    # Shared constants
│
├── tests/              # Test code
│   ├── conftest.py     # pytest fixtures & mocks
│   ├── test_webpage.py # WebPage tests (unit + Selenium integration)
│   ├── test_webpage_playwright.py  # Playwright tests
│   ├── test_webfile.py # WebFile tests (unit & integration)
│   ├── test_hlsfile.py # HLSFile tests
│   ├── test_console.py                    # Console registry/nginx/UI image
│   ├── test_playwright_hub.py             # Console Playwright Hub relay/registry
│   ├── test_playwright_node.py            # Console Playwright node wrapper
│   ├── test_playwright_session_manager.py # Console Playwright session manager API
│   ├── test_selenium_session_manager.py   # Console Selenium session manager API
│   └── test_utils.py   # Utility tests
│
├── docs/               # Documentation
│   ├── architecture.md # Module responsibilities and design decisions
│   ├── development.md  # Development guide (this file)
│   ├── operations.md   # Grid/Hub operation and Docker
│   └── testing.md      # Testing guide
│
├── servers/            # Container servers (flat, family-prefixed)
│   ├── playwright_hub.py               # Hub relay + node registry
│   ├── playwright_node.py              # launch-server node
│   ├── playwright-entrypoint-node.sh   # Xvfb/x11vnc/noVNC chain
│   ├── playwright_session_manager.py   # Playwright sessions + state resources
│   └── selenium_session_manager.py     # Selenium sessions (Grid REST)
│
└── pyproject.toml      # Project configuration
```

For module responsibilities and design decisions, see
[architecture.md](architecture.md). Test counts and line counts are
intentionally not listed here; use `pytest --collect-only -q` for the
current test inventory.

---

## Versioning

### Version Scheme

Follows SemVer (major.minor.patch).

| Bump | Criteria |
|------|----------|
| major | Incompatible API changes |
| minor | Backward-compatible feature additions |
| patch | Backward-compatible bug fixes |

### Tag Format

```
v<major>.<minor>.<patch>
```

Examples: `v1.0.0`, `v1.1.0`, `v2.0.0`

### Version Resolution

Resolved automatically by setuptools-scm from Git tags.
Not written to files; obtained at runtime via `pyscraper.__version__`.
Images that only `COPY` the sources cannot see `.git`: the release images
pass the CI-derived tag version via
`SETUPTOOLS_SCM_PRETEND_VERSION_FOR_PYSCRAPER`, and the devcontainer image
passes a placeholder (`0.0`) that its `postCreateCommand` later replaces with
the real version (the mounted workspace includes `.git`).

### Release Procedure

Keep `CHANGELOG.md` (the human-facing source of truth for breaking changes
and migration notes) up to date before cutting a release.

- Publishing happens only on a `vX.Y.Z` tag push whose commit is on the
  default branch; the workflow rejects tags from other branches. There is no
  manual publish path.
- **Tag a commit that contains the current workflow.** A tag push runs the
  workflow stored in the tagged commit (`release.yml` on current commits;
  older commits may use `docker.yml`), so tagging an older commit
  re-runs the publishing rules of that commit (older commits still push
  `latest` unconditionally and would move it backwards). Cut hotfixes from
  the tip of the default branch as a new patch release; do not tag commits
  from previous release lines.
- Release tags are immutable: never re-push or move one. Rebuild with current
  base images by cutting a patch release; re-running the failed jobs of an
  interrupted release is the only sanctioned overwrite.
- Builds push only `X.Y.Z`; a final job aliases `latest` and `X.Y` after every
  image published, and checks that both resolve to the released digest.
- The same run publishes the Helm chart after the images and channel moves.
  The chart version is taken from the tag (`helm package --version` /
  `--app-version`), so the release commit does not bump `Chart.yaml`. Empty
  pyscraper image tags follow the packaged appVersion; update the `tag` of
  the `images.selenium.hub`, `.chrome`, and `.firefox` entries in
  `charts/pyscraper/values.yaml` only when those images change. Add a
  `## [X.Y.Z]` section to `CHANGELOG.md` in the release commit;
  `validate_release` fails without it and runs before any image build.
  Chart-only fixes use the next patch tag, not a separate chart release. Do
  not move a tag after a failed validation; cut a new patch tag.
- After the run, check the `Move latest and X.Y channels` job log: it prints
  one `moved ... -> X.Y.Z` line per image and registry. A release that moves
  both channels prints 36 lines (9 images x 2 registries x 2 channels); a
  patch release that is the newest in its minor but not overall moves only
  `X.Y` (18 lines), and a tag that is neither the newest overall nor the
  newest in its minor moves nothing (a notice is printed instead). A missing
  line means the image list in that job drifted from the build matrix.
  Confirm that `Publish Helm chart to GHCR` also succeeded; if only that job
  failed, use **Re-run failed jobs** to avoid rebuilding the images.
- Protect `v*` tags with a repository ruleset: no updates, no deletions, and
  restrict who may create tags (a tag on an old commit bypasses the rules
  above).

```bash
# Create a GitHub Release (creates tag + release notes + triggers the release workflow)
# gh CLI is pre-installed on GitHub Actions runners and in the devcontainer
gh release create v1.1.0 --generate-notes

# For a hotfix, cut a patch release from the default branch tip. Do not pass
# --target <old commit>: a tag on an older commit runs that commit's workflow.
gh release create v1.1.1 --generate-notes
```

### Changelog

`CHANGELOG.md` is the human-facing record of changes. Sections are numbered
by version without dates; the release date lives in the Git tag / GitHub
Release. The Python version is derived from the tag by setuptools-scm, and
the Helm chart is packaged with the same tag, so a release needs no
`Chart.yaml` version bump. The release commit must add a `## [X.Y.Z]`
CHANGELOG section (validated before images are built). When starting a new
cycle, add a `## [Unreleased]` section at the top.

---

## Test-Driven Development

### Development Flow

```bash
# 1. Write tests for new feature (tests/test_*.py)
# 2. Verify test fails
pytest tests/test_your_module.py::test_new_feature -v

# 3. Implement feature
# 4. Verify test passes
pytest tests/test_your_module.py::test_new_feature -v

# 5. Run all unit tests
pytest tests/ -v

# 6. Add integration tests if needed
pytest tests/ -m integration -v
```

For test-writing guidelines (unit vs integration examples), mock
infrastructure, and execution strategy, see [testing.md](testing.md).

---

## Coding Conventions

### Python Style

```python
# Follow PEP 8
# Indentation: 4 spaces
# Line length: 99 characters max (see [tool.ruff] in pyproject.toml)

# Class names: PascalCase
class WebPageRequests:
    pass


# Function/variable names: snake_case
def download_file(url, filename):
    file_path = Path(filename)
    ...


# Constants: UPPER_CASE
DEFAULT_TIMEOUT = 10
MAX_RETRIES = 3
```

### Docstrings

```python
def download_file(url: str, directory: Path) -> Path:
    """Download a file from the specified URL.

    Args:
        url: Download source URL
        directory: Destination directory

    Returns:
        Path to the downloaded file

    Raises:
        WebFileError: When download fails
    """
    ...
```

---

## Contributing

### Pull Request Workflow

1. **Create or check Issue**
2. **Create branch**
   ```bash
   git checkout -b feature/your-feature
   ```

3. **Development**
   - Write code
   - Write tests
   - Run unit tests

4. **Commit**
   ```bash
   pytest tests/ -v
   git add -A
   git commit -m "Add your feature"
   ```

5. **Push**
   ```bash
   git push origin feature/your-feature
   ```

6. **Create Pull Request**
   - Create PR on GitHub
   - CI/CD runs unit tests
   - Wait for review

7. **After Merge**
   - Integration tests are opt-in (`pytest -m integration`) and are not
     run in CI; run them locally when the change touches browser or
     network code.

---

## References

### External Documentation
- [pytest](https://docs.pytest.org/)
- [requests](https://requests.readthedocs.io/)
- [lxml](https://lxml.de/)
- [Selenium](https://selenium-python.readthedocs.io/)
- [Playwright](https://playwright.dev/python/)
- [ffmpy](https://github.com/Ch00k/ffmpy)

### Project Documentation
- [architecture.md](architecture.md) - Module responsibilities and design decisions
- [operations.md](operations.md) - Grid/Hub operation and Docker
- [testing.md](testing.md) - Testing guide
- [downloading.md](downloading.md) - Temporary paths, overrides, and filename resolution
