# Testing Guide

This guide explains how to run tests in the pyscraper project.

## Overview

Pyscraper maintains two distinct types of tests: **Unit Tests** and **Integration Tests**.

| Test Type | External Dependencies | Speed | Default Execution | Use Case |
|-----------|----------------------|-------|-------------------|----------|
| **Unit Tests** | None (mocked) | Fast (offline) | ✅ Yes | Daily development, CI/CD |
| **Integration Tests** | Yes (real services) | Slow (minutes) | ❌ No | Pre-release verification |

```sh
# Current counts change over time; check with:
pytest --collect-only -q              # all tests
pytest --collect-only -q -m "not integration"  # unit only
pytest --collect-only -q -m integration        # integration only
```

---

## Quick Start

```bash
# Unit tests only (default, recommended)
pytest tests/

# Integration tests only
pytest tests/ -m integration -v

# All tests
pytest tests/ -m "" -v
```

---

## Unit Tests

### Characteristics

- ✅ **No external dependencies**: All external services are mocked
- ✅ **Fast execution**: Runs offline against mocks
- ✅ **Offline capable**: No internet connection required
- ✅ **100% reproducible**: Environment-independent
- ✅ **CI/CD friendly**: Can run on every commit

### Execution

```bash
# Default execution (unit tests only)
pytest tests/

# Explicit specification
pytest tests/ -m "not integration"

# Verbose output
pytest tests/ -v

# Coverage measurement
pytest tests/ --cov=pyscraper --cov-report=html
```

### Test Coverage (unit)

Covered components (exact counts vary over time; see above):
- WebFile (HTTP downloads, range, error handling, progress, file I/O)
- HLSFile (stream parsing, segments, FFmpeg, cache)
- Utils (CachedGenerator, LazyList)
- WebPage / WebPageRequests / WebPageCurlCffi (fake curl_cffi module) / WebPagePlaywright (HTML, XPath, encoding, proxy)

### Optional browser extras

Selenium, Playwright, and curl_cffi are optional extras. The full unit suite
(which collects all backend tests) needs all three:

```bash
pip install -e ".[console,selenium,playwright,curl-cffi]"
```

To verify a single extra or the no-extra import behavior, run:

```bash
pytest tests/test_optional_extras.py -v
```

CI runs this test file in a matrix for `.[console]`, `.[console,selenium]`,
`.[console,playwright]`, `.[console,curl-cffi]`, and
`.[console,selenium,playwright]`, alongside core HTTP/cookie tests. When the
matching extra is installed, the Selenium lane also runs
`tests/test_cookies_backends.py`, the Playwright lane runs
`tests/test_webpage_playwright.py`, and the curl-cffi lane runs
`tests/test_webpage_curl_cffi.py` unit tests. `tests/test_optional_extras.py` simulates
missing modules via subprocess import blocking and checks the install hints.

### Tool-dependent tests

The console image tests (`tests/test_console.py`) exercise the real
render pipeline. They are skipped when the tool is missing, so a local
run without them is expected to show a few skips:

- `yq` (YAML -> JSON) and `jq` (`console/generate.jq`) for the
  entrypoint/rendering tests. `.github/workflows/tests.yml` installs the
  pinned `yq`; `jq` is installed if missing (not pinned).
- `nginx` for the generated-config syntax check
  (`TestNginxSyntax`). CI installs nginx if missing (not pinned); without it
  those syntax checks are skipped locally.

### UI tests and their limits

The console UI tests (`TestUI`) assert static wiring: document titles, the
`<base>/config.json` fetch, role-based URLs, `ui` options handling, lazy
iframe loading, the state selector, saved-state flags, fail-closed guards,
and single-flight conditions. They do not execute the JavaScript: no DOM
runner (jsdom and friends) is used, so dead code and condition ordering are
not covered by tests. State transitions in the view (stale response
handling, list/session reconciliation, unsaved-close confirmation) are
guarded by the real-image smoke checks and code review instead.

---

## Integration Tests

### Characteristics

- ⚠️ **Environment dependent**: Uses actual HTTP, Curl, Selenium, Playwright
- ⚠️ **Slow execution**: Takes seconds to minutes
- ⚠️ **Network required**: Internet connection necessary
- ⚠️ **Environment specific**: Requires browsers, curl installation
- ⚠️ **Selective execution**: Excluded by default

### Execution

```bash
# Integration tests only
pytest tests/ -m integration -v

# Control via environment variable
INTEGRATION_TEST=1 pytest tests/ -v

# All tests (unit + integration)
pytest tests/ -m "" -v
```

### Test Coverage (integration)

- WebFile HTTP (real httpbin.org, range, redirect, timeout, Content-Type) — `tests/test_webfile.py::TestWebFileIntegration`
- WebPageCurlCffi (optional `curl-cffi` extra; local server for cookie policy, redirects, attribute capture, impersonation) — `tests/test_webpage_curl_cffi.py` unit/integration tests (module skipped when `curl_cffi` is not installed)
- WebPageCurl (real curl execution, HTML/XPath) — `tests/test_webpage.py::TestWebPageCurl` (may fail in restricted networks)
- Selenium (Firefox/Chrome, WebDriver, JS, DOM) — `tests/test_webpage.py::TestWebPageSeleniumFirefox`, `TestWebPageSeleniumChrome`
- Playwright (Chromium/Firefox/WebKit remote via Hub, storage_state round-trip) — `tests/test_webpage_playwright.py::TestWebPagePlaywrightIntegration`

### Requirements

```bash
# Network connectivity
ping httpbin.org
ping temeteke.github.io

# Optional curl_cffi backend tests
pip install -e ".[curl-cffi]"

# Browser backend tests
pip install -e ".[selenium,playwright]"

# Curl command
curl --version

# Browser drivers (for Selenium)
# Firefox: geckodriver
# Chrome: chromedriver
```

Grid and Hub URLs are configured via environment variables; see
[operations.md](operations.md) for the full setup (`SELENIUM_*_URL`,
`PLAYWRIGHT_*_URL`). On the host, start the Compose stack with `make up` before
running integration tests. In the Dev Container, VS Code starts the stack from
the same Compose files, and `.devcontainer/compose.yaml` provides
`PLAYWRIGHT_HUB_WS_URL`. On the host without that variable, the tests fall back
to `docker inspect`; container IPs are reachable on Linux hosts but not through
Docker Desktop networking.

---

## Execution Strategy

### Local Development

```bash
# Normal development (unit tests only)
pytest tests/

# Specific module only
pytest tests/test_webfile.py -v

# Coverage measurement
pytest tests/ --cov=pyscraper --cov-report=html
```

### Before Commit

```bash
# Ensure all unit tests pass
pytest tests/ -v

# Commit if successful
git add -A
git commit -m "..."
```

### Pull Request (CI/CD)

```yaml
# GitHub Actions example
- name: Run unit tests
  run: pytest tests/ -v --cov=pyscraper
```

**Executed tests:**
- ✅ Unit tests (see counts via `collect-only`)
- ✅ Helm chart lint/package/template (the `chart` job)
- ✅ Console config validation through `console/generate.jq`
  (`scripts/check-console-config.sh`)
- ❌ Integration tests (excluded)

### After Main Branch Merge

Integration tests are **not** run in CI; they are opt-in and require
network/browsers. Run them locally when a change touches browser or
network code (see [development.md](development.md)):

```bash
pytest tests/ -m integration -v
```

### Before Release

```bash
# Run all tests
pytest tests/ -m "" -v

# Or
pytest tests/ --override-ini="addopts=" -v
```

**Executed tests:**
- ✅ Unit tests
- ✅ Integration tests

---

## Practical Usage

### Running Specific Tests

```bash
# By file
pytest tests/test_webfile.py

# By class
pytest tests/test_webfile.py::TestWebFile

# By method
pytest tests/test_webfile.py::TestWebFile::test_download_unlink

# Pattern matching
pytest tests/ -k download              # Tests containing "download"
pytest tests/ -k "not slow"            # Tests not containing "slow"
```

### Debug Options

```bash
# Verbose output
pytest tests/ -v                       # verbose
pytest tests/ -vv                      # more verbose

# Debugging on failure
pytest tests/ -x                       # Stop at first failure
pytest tests/ -s                       # Show stdout
pytest tests/ --lf                     # Run last failed tests only
pytest tests/ --pdb                    # Start debugger on failure

# Stack trace control
pytest tests/ --tb=short               # Short trace
pytest tests/ --tb=no                  # No trace
```

### Coverage Measurement

```bash
# Measure coverage
pytest tests/ --cov=pyscraper

# Generate HTML report
pytest tests/ --cov=pyscraper --cov-report=html
open htmlcov/index.html

# Show missing lines
pytest tests/ --cov=pyscraper --cov-report=term-missing
```

### Parallel Execution

```bash
# Parallel execution (requires pytest-xdist)
pip install pytest-xdist

# 4 processes
pytest tests/ -n 4

# Auto-detect CPU cores
pytest tests/ -n auto
```

---

## Writing New Tests

### Unit Tests (Recommended)

```python
# tests/test_your_module.py


def test_download_file():
    """Test file download functionality"""
    # No marker needed (defaults to unit test)
    # External HTTP dependencies are automatically mocked

    wf = WebFile("https://example.com/file.txt")
    with wf as f:
        content = f.read()
        assert len(content) > 0
```

### Integration Tests

```python
# tests/test_your_module.py


@pytest.mark.integration
def test_download_real_file():
    """Test file download with actual HTTP communication"""
    # Actual network access occurs

    wf = WebFile("https://httpbin.org/bytes/1024")
    with wf as f:
        content = f.read()
        assert len(content) == 1024
```

---

## FAQ

### Q: Why separate unit and integration tests?

**A:** To balance development speed and quality.

- **Unit tests**: Fast offline feedback enables TDD
- **Integration tests**: Verify real-world compatibility

Having both enables fast development cycles and safe releases.

### Q: Shouldn't curl and Selenium tests be separate categories?

**A:** No, both are "environment-dependent tests" in the same category.

- Both require external dependencies
- Both should not run by default
- Same execution timing (pre-release, scheduled runs)

The only difference is the type of dependency (HTTP vs Curl vs Browser), but they're essentially the same.

### Q: Should all tests run every time?

**A:** No, use different strategies for different situations.

| Situation | Tests to Run | Reason |
|-----------|-------------|--------|
| During development | Unit tests only | Fast feedback |
| Before commit | Unit tests only | CI/CD cost reduction |
| Before release | All tests | Production compatibility check |

---

## Troubleshooting

### Tests Not Found

```bash
# Check collected tests
pytest tests/ --collect-only

# Verbose display
pytest tests/ --collect-only -v

# Check markers
pytest --markers
```

### Slow Tests

```bash
# Identify slowest tests
pytest tests/ --durations=10

# Parallel execution
pytest tests/ -n auto
```

### Mocks Not Working

```bash
# Check fixtures
pytest tests/ --fixtures | grep mock

# Check markers
pytest --markers

# Check environment variables
echo $INTEGRATION_TEST
```

### Integration Tests Failing

```bash
# Check network connectivity
curl https://httpbin.org/get

# Check curl command
curl --version

# Extend timeout (requires the pytest-timeout plugin)
pip install pytest-timeout
pytest tests/ -m integration -v --timeout=300
```

---

## Useful Aliases

Add to `.bashrc` or `.zshrc`:

```bash
# Unit tests
alias ptu='pytest tests/'
alias ptuv='pytest tests/ -v'

# Integration tests
alias pti='pytest tests/ -m integration -v'

# All tests
alias pta='pytest tests/ -m "" -v'

# Unit tests with coverage
alias ptc='pytest tests/ --cov=pyscraper --cov-report=html'

# Last failed tests only
alias ptlf='pytest tests/ --lf -v'
```

Usage:
```bash
ptu        # Run unit tests
pti        # Run integration tests
pta        # Run all tests
ptc        # Measure coverage
```

---

## Summary

**Benefits of two-tier test classification:**

- ✅ **Faster development**: Unit tests provide fast offline feedback
- ✅ **Quality assurance**: Integration tests verify production compatibility
- ✅ **CI/CD cost reduction**: Default is unit tests only
- ✅ **Clear strategy**: explicit guidance on when to run what
- ✅ **Industry standard**: Standard test classification approach

This strategy enables both fast development cycles and high-quality releases.

---

## References

- [pytest official documentation](https://docs.pytest.org/)
- [pytest-cov plugin](https://pytest-cov.readthedocs.io/)
- [pytest-xdist plugin](https://pytest-xdist.readthedocs.io/)
