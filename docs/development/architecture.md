# Architecture

Internal structure, module responsibilities, and key design decisions for
PyScraper. Behavioral contracts live in the
[specifications](../spec/README.md); this document explains how the
implementation is organized and why.

No line numbers, test counts, or coverage figures are listed here; they rot
after refactors. Use `pytest --collect-only -q` for the current test inventory.

## Module responsibilities

```text
pyscraper/
  __init__.py              Public API (lazy optional exports)
  errors.py                Common PyscraperError base for all families
  constants.py             Shared constants
  utils.py                 URL and file-name helpers
  session/
    __init__.py            Public session exports and lazy optional aliases
    _api.py                Public session adoption and factory implementations
    cookies.py             Known-session cookie adapters and SessionCookieMixin
    lifecycle.py           Consumer-side HTTP session lifecycle/headers/UA mixin
    state.py               Consumer-side canonical cookie and bound-session state
    translation.py         Session exception translation view and deprecated in-place adoption
    requests.py            Owned requests Session and cookie-policy helpers
    curl_cffi.py           Optional owned curl_cffi session subclass
  http_session.py          Deprecated compatibility shim for session.lifecycle
  requests.py              Deprecated compatibility shim for session.requests
  sessions.py              Deprecated compatibility shim for session
  webfile/
    __init__.py            Public WebFile exports and compatibility re-exports
    errors.py              WebFile* exception hierarchy
    base.py                FileIOBase, WebFileMixin, MyTqdm
    naming.py              Content-Disposition and filename resolution helpers
    range.py               Content-Range / Content-Length / encoding helpers
    core.py                WebFile
  hlsfile/
    __init__.py            Public HlsFile exports and compatibility re-exports (hls extra)
    _deps.py               Optional ffmpy/m3u8 import guards
    errors.py              HlsFileError
    paths.py               Temporary directory and URL path helpers
    core.py                HlsFile
  webpage/
    __init__.py            WebPage public exports
    errors.py              WebPage* exception hierarchy
    base.py                Abstract WebPage base, parser mixin, element class
    http.py                Shared HTTP page lifecycle mixin and reachability
    helpers.py             Generic URL, proxy, dump, and scroll helpers
    requests.py            requests-based backend (WebPage; compatibility alias WebPageRequests)
    curl.py                curl subprocess backend (WebPage; compatibility alias WebPageCurl)
    curl_cffi.py           Optional curl_cffi backend (guarded import; WebPage; compatibility alias WebPageCurlCffi)
    selenium/
      __init__.py          Selenium package exports and compatibility aliases
      base.py              Shared Selenium helpers, element, SeleniumWebPage base
      firefox.py           Selenium Firefox variant (WebPage)
      chrome.py            Selenium Chrome variant (WebPage)
    playwright/
      __init__.py          Playwright package exports and compatibility aliases
      base.py              Shared Playwright helpers, element, PlaywrightWebPage base, CaptureSession
      chromium.py          Playwright Chromium variant (WebPage)
      firefox.py           Playwright Firefox variant (WebPage)
      webkit.py            Playwright WebKit variant (WebPage)
  cookies/
    __init__.py            Cookie public API exports
    model.py               Canonical model and stdlib conversion
    http_headers.py        Set-Cookie parsing and cookie attribute marking
    store.py               CookieStore, apply_cookie_jar, and jar/lock helpers
    session_store.py       Compatibility re-exports for cookie store helpers
    legacy_containers.py   Legacy structural cookie container adapters
    selenium.py            Selenium cookie conversion
    playwright.py          Playwright cookie conversion
    requests_adapter.py    requests jar and prepared-request host-only policy
```

### Public API and compatibility layers

Public imports are the names documented in the
[specifications](../spec/README.md) and exported by public package
namespaces: `pyscraper`, `pyscraper.cookies`, `pyscraper.session`,
`pyscraper.webpage` (base API and canonical backend modules), `pyscraper.webfile`,
and `pyscraper.hlsfile`. Each public package's `__all__` defines its supported
star-import surface; attributes outside `__all__` are internal implementation
details without an import-compatibility guarantee. `RequestsMixin` in
`pyscraper.session.requests` and `SessionCookieMixin` in
`pyscraper.session.cookies` are public extension points for custom HTTP
session integration; they are imported from those modules rather than from the
`pyscraper` or `pyscraper.session` packages.

Legacy backend class names and their top-level/package exports
(`WebPageRequests`, `WebPageCurl`, `WebPageCurlCffi`, `WebPageSelenium*`,
`WebPagePlaywright*`) are supported compatibility aliases to the same canonical
classes and remain in their public `__all__` exports.

Internal submodules such as `pyscraper.cookies.store`,
`pyscraper.cookies.legacy_containers`, `pyscraper.webpage.helpers`, and the
`base`/`core` modules under backend packages are implementation details without
an import-compatibility guarantee.

Deprecated compatibility layers are retained temporarily and emit
`DeprecationWarning` when accessed from their legacy namespace:

- `PyscraperRequestsSession` / `PyscraperCurlCffiSession` and the
  `pyscraper.requests` / `pyscraper.sessions` / `pyscraper.http_session` shims
- top-level `CaptureSession` / `RequestEntry` aliases (use
  `pyscraper.webpage.playwright.base`)
- package-level helper re-exports in `pyscraper.webfile`, `pyscraper.hlsfile`,
  `pyscraper.webpage.base`, and `pyscraper.webpage`
- the `pyscraper.cookies.session_store` compatibility module

New deprecated internal compatibility names are excluded from public `__all__`
/ star-import surfaces. Legacy top-level aliases that were already public in
previous releases (`CaptureSession`, `RequestEntry`, `PyscraperRequestsSession`)
remain in their conditional public `__all__` surfaces during the deprecation
period for source compatibility while emitting `DeprecationWarning`. All
deprecated compatibility names will be removed in a future major release. New
code should use the canonical names documented in the specifications.

### Implementation entry points

- Public API: [`pyscraper/__init__.py`](../../pyscraper/__init__.py)
- Shared sessions and file handling:
  [`pyscraper/session/`](../../pyscraper/session),
  [`pyscraper/webfile/`](../../pyscraper/webfile),
  [`pyscraper/hlsfile/`](../../pyscraper/hlsfile)
- Services: [`servers/playwright_hub.py`](../../servers/playwright_hub.py),
  [`servers/playwright_node.py`](../../servers/playwright_node.py),
  [`servers/playwright_session_manager.py`](../../servers/playwright_session_manager.py),
  [`servers/selenium_session_manager.py`](../../servers/selenium_session_manager.py)
- Console: [`console/entrypoint.sh`](../../console/entrypoint.sh),
  [`console/generate.jq`](../../console/generate.jq),
  [`console/config.yaml`](../../console/config.yaml)
- Local stack and tests: [`compose.yaml`](../../compose.yaml),
  [`tests/conftest.py`](../../tests/conftest.py)

### Repository layout

```text
pyscraper/
├── pyscraper/              # Library source (module tree above)
├── tests/                  # Unit and integration tests
│   ├── conftest.py         # Autouse fixtures and mocks
│   └── test_*.py
├── servers/                # Hub, node, and session-manager services
├── console/                # Console registry, entrypoint, UI, and nginx config
├── charts/pyscraper/       # Helm chart
├── docs/                   # spec/, operations/, development/
├── scripts/                # CI and validation helper scripts
├── .github/workflows/      # CI and release workflows
├── Dockerfile.*            # Base, standalone, node, console, manager images
├── compose.yaml            # Local stack
├── Makefile                # Host-side stack and test convenience targets
├── setup.cfg               # Package metadata, dependencies, and extras
└── pyproject.toml          # Tooling, pytest, and ruff configuration
```

## Shared session and file architecture

- `HTTPSessionLifecycleMixin` owns the consumer-side HTTP session lifecycle,
  request headers, and default User-Agent handling. Canonical cookie and
  bound-session state is owned by `SessionCookieState` and accessed through
  lifecycle methods. `RequestsMixin` subclasses the lifecycle mixin to supply a
  requests session factory. The requests backend, `WebFile`, and `HlsFile` use
  `RequestsMixin`; the curl_cffi backend uses `HTTPSessionLifecycleMixin`
  directly.
  The full contract is in [Sessions](../spec/sessions.md).
- `WebFile` (`WebFileMixin`, `RequestsMixin`, `FileIOBase`) handles downloads
  with range requests, progress callbacks, and seek support.
- `HlsFile` (`HlsFileMixin`, `RequestsMixin`, `FileIOBase`) reuses the
  `WebFile` machinery for HLS segments (`HlsFileMixin` extends `WebFileMixin`);
  it is not a subclass of `WebFile`. Playlist retrieval is replaceable through
  `_web_file_class` / `_make_playlist_file()` or the lower-level
  `_fetch_playlist()` hook without duplicating variant selection or cookie
  merging. Custom `_web_file_class` implementations must accept `url` as the
  first positional argument and `session`, `headers`, `cookies`, `timeout`,
  and `exception_translator` as keyword arguments (or `**kwargs`). Custom
  fetch hooks own cookie collection when they raise.
  `clear_cache()` clears cached properties defined anywhere in the MRO.
- Temporary paths are canonical `temp_file` / `temp_directory` properties with
  call-local (non-mutating) overrides. `HlsFile` builds segment `WebFile`s from
  the resolved directory rather than the cached `web_files`, so a prior
  `exists()` cannot pin a stale directory, and it validates `temp_directory`
  before `shutil.rmtree`. The final move uses `shutil.move`. See the
  [Downloads specification](../spec/downloads.md) for the defaults, override
  and cleanup contract, safety guard, and `Content-Disposition` rules.
- `utils.py` provides shared URL/file-name helper functions.

## Design decisions

### Two-tier test classification

Unit tests (mocked, fast, offline) run by default; integration tests (real
network/browsers, slow) are opt-in via `@pytest.mark.integration`. Rationale:
fast feedback during development with production compatibility verified before
releases. See [Testing](testing.md).

### Mock everything by default

Autouse fixtures in `tests/conftest.py` mock HTTP, FFmpeg, user-agent
generation, and curl for non-integration tests. Rationale: speed, offline
capability, and reproducibility.

### Grid/Hub routing via capabilities

- Selenium: the client forwards `node=` as the `pyscraper:node` Grid
  capability; nodes declare matching stereotypes so the distributor routes
  sessions to the node hosting the requested persistent profile.
- Playwright: `servers/playwright_hub.py` keeps a node registry and relays
  `launch-server` websocket connections; nodes are stateless and
  interchangeable, persistence is client-owned via `storage_state`, and the Hub
  is fail-closed (unknown requests are rejected, never misrouted). Selenium
  keeps node-owned profiles; the ownership models are deliberately separated.
- Rationale: fixed profiles live on specific nodes, so Selenium routing must be
  explicit rather than load-balanced; Playwright sessions are disposable, so
  the Hub stays a simple relay. See
  [Selenium Grid operations](../operations/selenium.md) and
  [Playwright Hub operations](../operations/playwright.md).

### Playwright persistence model

Selenium and Playwright persist sessions differently, so pyscraper treats
them differently on purpose:

- Selenium: the node (browser side) owns a persistent profile (`profile`). A
  fixed Grid node keeps the profile volume and the client routes to it with
  `node=`. Persistence is closed on the node side.
- Playwright: `storage_state` (JSON of cookies + localStorage) is read with
  `new_context(storage_state=...)` and written with
  `context.storage_state(path=...)`. It works for every browser and can be
  held client-side. Remote Playwright persistence is therefore client-owned;
  local `profile=` still launches a browser-side persistent context. The
  ownership models are deliberately separated and never mixed.

CDP cannot provide the same for all browsers:

- `connect_over_cdp` is Chromium-only; Firefox/WebKit have no CDP, so a remote
  persistent profile cannot be built for them.
- Reusing a persistent context over CDP requires the node to expose CDP and the
  Hub to resolve `/json/version` into a websocket -- a Chromium-only special
  case inside the Hub.
- A shared default context (`contexts[0]`) cannot be owned by the client,
  complicates lifecycle flags, and cannot be shared by parallel sessions.

Therefore the Hub relays Playwright's standard `launch-server` (`ws://`) for
all browsers, nodes are stateless and interchangeable, remote persistence is
unified on `storage_state`, and the Hub stays a simple relay. Remote
persistence works the same way for Chromium, Firefox, and WebKit.

### Console and session managers

`console` (dedicated `Dockerfile.console` image, published as
`temeteke/pyscraper-console`) is the single browser entry point: tile overview,
single-browser views (`/view/<id>`), raw noVNC (`/vnc/<id>/`), and `/api/`
proxies to the session managers. It is registry-driven: at start
`console/entrypoint.sh` validates `console/config.yaml` with
`console/generate.jq` (jq) and renders the nginx config
(`/etc/nginx/conf.d/console.conf`) and the UI's target list
(`/run/console/config.json`, served at `<base>/config.json`);
`/etc/resolv.conf` supplies the resolver. The registry carries `ui` (columns /
group_by / tile_min_width / tile_aspect), optional root `context_options`
(Playwright context defaults merged per target), and `targets` with `label`,
`framework`, `browser`, optional `node`/`group`, `storage_state.states`, and
`novnc` upstreams.

`servers/playwright_session_manager.py` (open/close/save via the Hub relay, one
owner thread per session, `storage_state` load/save, plus the `states` id
resource; `context_options` is passed to `new_context`) and
`servers/selenium_session_manager.py` (open/close via the Grid REST API, no
state restore) are both FastAPI apps (Pydantic validation, `422` on invalid
bodies, auto-generated `/openapi.json` + `/docs`), published alongside the
console. The browser target field is `browser` (renamed from `target` in
v2.0.0). The Hub registry and the node's Python wrapper stay stdlib-only (the
node image also ships Playwright). State files live in the `session-states`
compose volume shared with the host. No auth (closed compose network, local dev
use). See [Console and session managers](../operations/console.md).

### Trust boundary: closed network, trusted clients

The console stack assumes a closed compose network and trusted clients.
Consequences, decided deliberately and not to be re-litigated in review without
new threat information:

- Error details are returned verbatim (`str(exc)` in `{"detail"}`) and
  reflected validation input is Starlette's default (untruncated). No
  fixed-message substitution, no truncation helpers, no body-size cap on client
  requests.
- `<base>/config.json` is served unauthenticated: it exposes the registry's
  target metadata, including storage-state labels/prefill URLs and resolved
  `context_options` (`extra_http_headers` values included). Do not put secrets
  (tokens, `Authorization`, `Cookie`) in `states[].url` or
  `context_options.extra_http_headers`.
- There is no `?force` escape hatch. Restarting the owning manager container
  only discards the in-memory handle; the Grid session or node-side browser is
  NOT released by that restart and must be cleaned up separately (see the
  recovery note in
  [Console and session managers](../operations/console.md#session-managers)).
- Prior reflection-hardening work (custom 422 handler, `_safe_str`,
  `_truncate_*`, 413 middleware, `?force`) was removed for this reason. Future
  review findings of the form "unbounded reflection" should be closed by
  pointing here unless the trust assumption changes.

### Error model

Error translation is part of the public contract and lives in the
[error specification](../spec/errors.md). The design rule is that translation
happens at public boundaries, preserves the original cause, and does not add
automatic transient/permanent classification or retries.

### Error translation details

`WebFile` declares `urllib3>=2.8.0,<3` directly: 2.8.0 is the first release
with every published advisory fixed, 1.26 is EOL, and the tests cover the
2.x-only `NameResolutionError`; the `<3` cap matches requests' own constraint.

`open_response()` maps request-side failures into the `WebFileRequestError`
hierarchy: `ConnectTimeout` → `WebFileConnectTimeoutError`, `SSLError` →
`WebFileSSLError`, `ProxyError` → `WebFileProxyError`, `ReadTimeout` →
`WebFileReadTimeoutError`, generic `Timeout` → `WebFileRequestTimeoutError`,
`TooManyRedirects` → `WebFileRedirectError`, other `ConnectionError` →
`WebFileConnectionError`, and other `RequestException` →
`WebFileRequestError`. `read()` maps `urllib3` failures by type, checking
specific types before their bases:

- `SSLError` / `ProxyError` → `WebFileSSLError` / `WebFileProxyError`.
- `NameResolutionError` / `NewConnectionError` → `WebFileConnectionError`
  (before `ConnectTimeoutError`, which they subclass).
- `ConnectTimeoutError` → `WebFileConnectTimeoutError`; `ReadTimeoutError` →
  `WebFileReadTimeoutError`; `TimeoutError` → `WebFileRequestTimeoutError`.
- `MaxRetryError` classifies its `reason` when possible, otherwise
  `WebFileConnectionError`.
- `ProtocolError`, `IncompleteRead`, and `InvalidChunkLength` become
  `WebFileConnectionError`.
- Everything else (`ResponseNotChunked`, `DecodeError`, other `HTTPError`
  such as `PoolError`) becomes the base `WebFileError`.

`ResponseNotChunked` is matched before `ProtocolError` because it subclasses
it. `ResponseNotChunked` is response-format misuse (also a `ValueError`), so it
is deliberately not a connection failure. Exceptions outside the
`urllib3.exceptions.HTTPError` hierarchy propagate unchanged. The original
timeout exception remains available as `__cause__`.

`WebFile` status handling keeps `response.raise_for_status()` as the automatic
check (controlled by `raise_for_status=True` by default). Standard
`requests.HTTPError` calls `WebFile.close()` as before. A custom Response
status exception is handled at `open_response()` with response-only cleanup;
the normal `open()` wrapper then runs the existing open-failure cleanup for an
owned session. `WebFile.raise_for_status()` is a direct status-code check that
does not invoke the translator.

### Version from Git tags

The version is resolved by setuptools-scm from `vX.Y.Z` tags at build time and
exposed as `pyscraper.__version__`; it is never written to source files. See
[Release](release.md) for the release procedure.
