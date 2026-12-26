# Testing

Testing strategy and commands for PyScraper. Test counts change over time;
use `pytest --collect-only -q` for the current inventory.

## Test tiers

| Test type | External dependencies | Speed | Default execution | Use case |
|-----------|-----------------------|-------|-------------------|----------|
| Unit | None (mocked) | Fast, offline | Yes | Daily development, CI |
| Integration | Real network/browsers | Slow | No | Pre-release verification |

```sh
# Unit tests only (default)
pytest tests/

# Integration tests only
pytest tests/ -m integration -v

# All tests
pytest tests/ -m "" -v

# Explicit integration switch (also disables automatic mocks)
INTEGRATION_TEST=1 pytest tests/ -v

# Inventory by tier
pytest --collect-only -q
pytest --collect-only -q -m "not integration"
pytest --collect-only -q -m integration
```

## Unit tests

Unit tests are fast, offline, and independent of the environment. Autouse
fixtures in [`tests/conftest.py`](../../tests/conftest.py) mock HTTP, subprocess
calls (curl and FFmpeg), and user-agent generation unless the test is marked
`integration`. Opt-outs use `no_mock`, `no_mock_http`, and
`no_mock_subprocess`. Unmocked external URLs fail explicitly. Check that file
before changing mock behavior.

```sh
pytest tests/ -m "not integration"
pytest tests/ -v
pytest tests/ --cov=pyscraper --cov-report=html
```

Covered areas (see `tests/` for the current files):

- `WebFile` (HTTP downloads, range, `Content-Disposition`, errors, progress,
  file I/O) and `HlsFile` (stream parsing, segment ordering, FFmpeg, cache,
  scratch preservation after failures)
- `WebPage` / `WebPageRequests` / `WebPageCurlCffi` (fake curl_cffi module) /
  `WebPageSelenium*` / `WebPagePlaywright*` (HTML, XPath, encoding, frame
  scope, profiles, `storage_state`, proxy, routing)
- Cookies, sessions/factories/adoption, error translation, and optional-extra
  import behavior
- Console rendering/UI wiring, Playwright Hub/node/session manager, and
  Selenium session manager

### Optional extras

Selenium, Playwright, curl_cffi, and HLS (`hls`) are optional extras. The full
unit suite needs all of them:

```sh
pip install -e ".[console,selenium,playwright,curl-cffi,hls]"
pytest tests/
```

To verify single-extra and no-extra import behavior:

```sh
pytest tests/test_optional_extras.py -v
```

CI runs this test file in a matrix for `.[console]`, `.[console,selenium]`,
`.[console,playwright]`, `.[console,curl-cffi]`, `.[console,hls]`, and
`.[console,selenium,playwright]`, alongside core HTTP/cookie tests. When the
matching extra is installed, the Selenium lane also runs
`tests/test_cookies_backends.py` and Selenium unit tests in
`tests/test_webpage.py`, the Playwright lane runs
`tests/test_webpage_playwright.py`, the curl-cffi lane runs
`tests/test_webpage_curl_cffi.py` unit tests, and the HLS lane runs
`tests/test_hlsfile.py` unit tests. `tests/test_optional_extras.py` simulates
missing modules via subprocess import blocking and checks the install hints.

### Tool-dependent tests

The console image tests (`tests/test_console.py`) exercise the real render
pipeline and are skipped when a required tool is missing:

- `yq` (YAML to JSON) and `jq` ([`console/generate.jq`](../../console/generate.jq)) for entrypoint and
  rendering tests. CI installs pinned `yq`; `jq` is installed if missing and is
  not pinned.
- `nginx` for generated-config syntax checks (`TestNginxSyntax`). CI installs
  nginx if missing and is not pinned; without it those syntax checks are
  skipped locally.
- `node` for `TestViewRequests`, which executes the real `requestJson` and
  `formatDetail` helpers from `console/view.html`. The tests skip when `node`
  is unavailable; CI relies on the runner-provided node.

A local run without these tools is expected to show a few skips.

### UI tests and their limits

The console UI tests (`TestUI`) mostly assert static wiring: document titles,
the `<base>/config.json` fetch, role-based URLs, `ui` options handling, lazy
iframes, the state selector, saved-state flags, fail-closed guards, and
single-flight conditions. Full browser DOM/state-transition execution is not
covered (no DOM runner or browser JS execution harness beyond the targeted
`TestViewRequests` helper checks); state transitions are covered by real-image
smoke checks and code review instead.

## Integration tests

Integration tests exercise real HTTP, curl, Selenium, and Playwright. They are
opt-in because they need network access, installed browsers/drivers, and a
running Grid/Hub stack.

```sh
pytest tests/ -m integration -v
pytest tests/ -m "" -v
```

Coverage highlights:

- `WebFile` HTTP (httpbin, range, redirect, timeout, Content-Type) -
  `tests/test_webfile.py::TestWebFileIntegration`
- `WebPageCurlCffi` (local server for cookie policy, redirects, attribute
  capture, impersonation) - `tests/test_webpage_curl_cffi.py` (module skipped
  when `curl_cffi` is not installed)
- `WebPageCurl` (real curl execution, HTML/XPath) -
  `tests/test_webpage.py::TestWebPageCurl` (may fail in restricted networks)
- Selenium (Firefox/Chrome, WebDriver, JS, DOM) -
  `tests/test_webpage.py::TestWebPageSeleniumFirefox`,
  `TestWebPageSeleniumChrome`
- Playwright (Chromium/Firefox/WebKit remote via Hub, `storage_state`
  round-trip) - `tests/test_webpage_playwright.py::TestWebPagePlaywrightIntegration`

Requirements:

```sh
# Network and optional extras
pip install -e ".[selenium,playwright,curl-cffi,hls]"

# Local tools
curl --version
# Selenium drivers: geckodriver, chromedriver
```

Grid and Hub URLs come from environment variables documented in
[Selenium Grid operations](../operations/selenium.md) and
[Playwright Hub operations](../operations/playwright.md) (`SELENIUM_*_URL`,
`PLAYWRIGHT_*_URL`). On the host, start the Compose stack with `make up`
before running integration tests. In the Dev Container, VS Code starts the
stack from the same Compose files and `.devcontainer/compose.yaml` provides
`PLAYWRIGHT_HUB_WS_URL`. On the host without that variable, tests fall back to
`docker inspect`; container IPs are reachable on Linux hosts but not through
Docker Desktop networking.

## CI and local workflow

CI runs `pytest tests/` for unit tests (plus chart and console-config checks)
and `pre-commit run --all-files` in a lint job. Integration tests are not run
in CI; run them locally when a change touches browser or network code.

Before committing:

```sh
pre-commit run --all-files
pytest tests/ -v
```

Before release:

```sh
# Run both tiers
pytest tests/ -m "" -v

# Equivalent when overriding configured addopts
pytest tests/ --override-ini="addopts=" -v
```

Useful focused runs:

```sh
pytest tests/test_webfile.py -v
pytest tests/test_webfile.py::TestWebFile::test_download_unlink -v
pytest tests/ -k download
pytest tests/ --lf
pytest tests/ --durations=10
```

Debugging runs:

```sh
pytest tests/ -vv
pytest tests/ -x
pytest tests/ -s
pytest tests/ --pdb
pytest tests/ --tb=short

# Parallel execution is not recommended for the current suite: several
# download tests use shared relative paths in the working directory.
```

Coverage:

```sh
pytest tests/ --cov=pyscraper --cov-report=term-missing
pytest tests/ --cov=pyscraper --cov-report=html
```

## Writing new tests

Use unit tests by default. No marker is needed because external dependencies
are mocked automatically:

```python
def test_download_file():
    wf = WebFile("https://example.com/file.txt")
    with wf as f:
        content = f.read()
        assert content
```

Mark tests that need real services with `@pytest.mark.integration`:

```python
@pytest.mark.integration
def test_download_real_file():
    wf = WebFile("https://httpbin.org/bytes/1024")
    with wf as f:
        assert len(f.read()) == 1024
```

## Troubleshooting

```sh
# Check collection and markers
pytest tests/ --collect-only -v
pytest --markers

# Show fixture/mock setup
pytest tests/ --fixtures

# Stop at the first failure or inspect stdout
pytest tests/ -x
pytest tests/ -s

# Check whether integration mode is active
echo "$INTEGRATION_TEST"
```

If integration tests fail, check network connectivity and `curl --version`, and
confirm that the Grid/Hub containers are running with the expected environment
variables.
