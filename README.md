# PyScraper

PyScraper is a Python library for scraping web content and downloading files. It provides utilities for handling web requests, parsing web pages, and downloading files.

## Features

- Handle web requests with custom headers and cookies
- Parse and extract content from web pages using XPath
- Support for Selenium WebDriver for dynamic web pages (optional extra)
- Support for Playwright (Chromium/Firefox/WebKit) for dynamic web pages (optional extra)
- Download HLS media files and merge segments (optional `hls` extra)
- Integration with Docker for easy setup and deployment

## Installation

To install PyScraper (HTTP and file downloads without browser or HLS extras):

```sh
pip install pyscraper
```

Browser backends are optional extras. Install only the ones you use:

```sh
pip install "pyscraper[selenium]"
pip install "pyscraper[playwright]"
pip install "pyscraper[selenium,playwright]"
```

For TLS-impersonating HTTP requests, install the optional `curl-cffi` extra:

```sh
pip install "pyscraper[curl-cffi]"
```

For HLS downloads, install the optional `hls` extra and have an `ffmpeg`
executable available on `PATH`:

```sh
pip install "pyscraper[hls]"
```

Importing an optional backend or HLS feature without its extra raises an
installation hint.

## Usage

```python
from pyscraper.webpage.requests import WebPage

with WebPage("https://example.com") as web_page:
    for element in web_page.get("//a"):
        print(element.text)
```

```python
from pyscraper.webpage.curl_cffi import WebPage

with WebPage("https://example.com", impersonate="chrome") as web_page:
    for element in web_page.get("//a"):
        print(element.text)
```

The optional curl_cffi backend raises an installation hint when the extra is
missing. `session=` and `impersonate=` cannot be used together.

```python
# Requires: pip install "pyscraper[selenium]"
from pyscraper.webpage.selenium.firefox import WebPage

with WebPage("https://example.com") as web_page:
    for element in web_page.get("//a"):
        print(element.text)
```

```python
# Requires: pip install "pyscraper[playwright]"
from pyscraper.webpage.playwright.chromium import WebPage

with WebPage("https://example.com") as web_page:
    for element in web_page.get("//a"):
        print(element.text)
```

Each backend module exposes its canonical class as `WebPage`:

- HTTP: `pyscraper.webpage.requests.WebPage`,
  `pyscraper.webpage.curl_cffi.WebPage`, and `pyscraper.webpage.curl.WebPage`
- Selenium: `pyscraper.webpage.selenium.firefox.WebPage` and
  `pyscraper.webpage.selenium.chrome.WebPage`
- Playwright: `pyscraper.webpage.playwright.chromium.WebPage`,
  `pyscraper.webpage.playwright.firefox.WebPage`, and
  `pyscraper.webpage.playwright.webkit.WebPage`

Legacy top-level exports such as `WebPageRequests`, `WebPageCurlCffi`, and
`WebPageSeleniumFirefox`, along with old import paths, remain supported
compatibility aliases for the canonical backend `WebPage` classes. Canonical
module imports are preferred. See the
[WebPage specification](docs/spec/webpages.md) for details.

For Grid/Hub routing (`node=`), profiles vs `storage_state`, and the browser
console, see [Operations](docs/operations/README.md) and the
[WebPage specification](docs/spec/webpages.md).

Pass `cookies=` at construction with a `{name: value}` mapping (treated as
host-only cookies for an HTTP(S) URL) or a `CookieJar` when domain, path,
secure, and expiry attributes matter. Read cookies through `cookies`, which
returns a detached `CookieJar` copy; use `cookies.get_dict()` for a simple
name/value view, or pass the `CookieJar` into a later constructor.

```python
from pyscraper import Cookie, CookieJar, WebFile

with WebFile("https://example.com/file", cookies={"session": "abc"}) as wf:
    wf.read()

jar = CookieJar([Cookie("sid", "abc", domain="example.com", path="/", secure=True)])
with WebFile("https://example.com/file", cookies=jar) as wf:
    cookies = wf.cookies
```

See the [Cookie specification](docs/spec/cookies.md) and
[Session specification](docs/spec/sessions.md) for cookie policies, session
factories, and extension points.

### Downloading files

`WebFile` and `HlsFile` download to a temporary path and move the result to the
final `file_path` when the transfer completes. `HlsFile` requires the `hls`
extra and an `ffmpeg` executable. See the
[Downloads specification](docs/spec/downloads.md) for temporary path defaults, per-call
overrides, cleanup, and `Content-Disposition` filename resolution.

## Testing

```sh
# Unit tests only (fast, offline, default)
pytest tests/

# Integration tests (requires network, browsers)
pytest tests/ -m integration -v
```

For details, see [Testing](docs/development/testing.md). To check the current
test inventory, use `pytest --collect-only -q` (test counts are
intentionally not hardcoded in docs).

## Docker

Prebuilt images are published to Docker Hub and GHCR on `vX.Y.Z` tag
pushes (the workflow matches `v[0-9]*`; always cut full `vX.Y.Z` tags).
The published set includes the browser console and both session managers, so
`make pull && make up` runs the whole stack from published images
and exposes the browser console through the local Traefik instance.
The same release workflow publishes the Helm chart (including the console)
to GHCR after the images and channel moves.
See [Docker operations](docs/operations/docker.md) for the image table, tag
semantics, and Compose/Traefik usage. For console UI and registry
configuration, see [Console operations](docs/operations/console.md).

`make up` starts the stack without forcing a rebuild; Compose builds an image
only when it is missing. Run `make build up` after changing source.
`make restart` only restarts existing containers and does not
apply `.env`, Compose, or image changes. Use `make pull` to refresh the published
images.

Kubernetes deployments use the Helm chart in `charts/pyscraper`; see
[Kubernetes operations](docs/operations/kubernetes.md).

Run Compose lifecycle targets (`up`, `down`, `restart`, `build`) on the Docker
host. The Dev Container keeps Docker access for reference targets (`ps`,
`ps-all`, `logs`, `config`, `pull`) and integration-test inspection, but
starting or managing the stack from inside the container is not supported.
`guard-host` enforces this for the Make targets. The normal stack and the Dev
Container share the `pyscraper` Compose project, so run one at a time.

Manage an existing Dev Container from the host with `make devcontainer-logs`,
`devcontainer-stop`, `devcontainer-down`, and `devcontainer-config`. `make down`
removes the services in the normal Compose files; the Dev Container `workspace`
can remain. `make devcontainer-down` removes all containers and networks in the
shared project. Close the Dev Container first. Starting it with plain Compose
bypasses Dev Container features and lifecycle commands such as
`postCreateCommand`; use VS Code's **Reopen in Container** /
**Rebuild Container**.

## Documentation

- [Documentation index](docs/README.md) - specifications, operations, and development guides
- [Changelog](CHANGELOG.md) - release notes and breaking changes
