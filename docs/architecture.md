# Architecture

Module responsibilities and key design decisions for PyScraper.
No line numbers, test counts, or coverage figures are listed here;
they rot after refactors. Use `pytest --collect-only -q` for the
current test inventory.

## Module responsibilities

```text
pyscraper/
  __init__.py              Public API (lazy optional-backend exports)
  errors.py                Common PyscraperError base for all families
  constants.py             Shared constants
  utils.py                 CachedGenerator, LazyList, URL helpers
  http_session.py          Backend-independent session/headers/cookie mixin
  requests.py              requests session factory mixin and host-only policy
  sessions.py              Public session adoption/factories
  webfile.py               File downloads (range, progress, file I/O)
  hlsfile.py               HLS playlists, segments, FFmpeg merging
  webpage/
    __init__.py            WebPage base API re-exports
    base.py                Abstract WebPage base, parser mixin, element class
    http.py                Shared HTTP page lifecycle mixin and reachability
    requests.py            requests-based backend
    curl.py                curl subprocess backend
    curl_cffi.py           Optional curl_cffi backend (guarded import)
    selenium.py            Optional Selenium backend (Firefox/Chrome)
    playwright.py          Optional Playwright backend (Chromium/Firefox/WebKit)
  cookies/
    __init__.py            Cookie public API exports
    model.py               Canonical model and stdlib conversion
    http_headers.py        Set-Cookie parsing and cookie attribute marking
    selenium.py            Selenium cookie conversion
    playwright.py          Playwright cookie conversion
    session_store.py       Session storage adapters (jar, wrapper, mapping)
    requests_adapter.py    requests jar and prepared-request host-only policy
```

### WebPage family

Selenium, Playwright, and curl_cffi are optional extras; importing a missing
backend raises an `ImportError` with the matching `pip install "pyscraper[...]"`
hint. Top-level `pyscraper` backend names are loaded lazily so core HTTP/file
use needs no browser dependencies. Direct attribute access on a missing optional
backend raises `ImportError` (so use `importlib.util.find_spec()` for feature
detection instead of `hasattr()`). `curl_cffi.requests` is imported when the
curl_cffi backend module loads, while its top-level export remains lazy.

`WebPage` is the abstract base class (HTML fetching/parsing contract,
XPath/CSS selectors). Each backend subclasses it:

- `WebPageRequests` (`WebPageHTTPMixin`, `RequestsMixin`, `WebPage`) - plain
  HTTP via `requests`
- `WebPageCurlCffi` (`WebPageHTTPMixin`, `HTTPSessionMixin`, `WebPage`) -
  optional curl_cffi backend (extra `curl-cffi`) with TLS
  impersonation. `curl_cffi.requests` is loaded by the backend module with an
  install hint, so importing `pyscraper` and using other backends work without
  the `curl-cffi` extra. The canonical jar is converted into curl_cffi's cookie
  container (preserving host-only and domain flags), and curl_cffi/libcurl
  handles request and redirect cookie matching, redirect limits, redirect
  safety modes, and credential handling. pyscraper only preserves response
  cookie attributes on cookies already stored by curl_cffi/libcurl. Because
  libcurl treats loopback (`localhost` / `127.0.0.1`) as a secure context,
  `Secure` cookies may be sent over plain HTTP to loopback; non-loopback HTTP
  requests do not receive `Secure` cookies (covered by integration tests).
  Externally supplied sessions remain borrowed transport. `session=` and
  `impersonate=` are mutually exclusive.
- `WebPageCurl` (`WebPage`) - `curl` subprocess for restricted environments
- `WebPageSelenium` (`WebPage`, abstract) - optional Selenium WebDriver
  backend (extra `selenium`) with `profile=` / `node=` / `capabilities=`
  support; `WebPageSeleniumFirefox` and
  `WebPageSeleniumChrome` are thin browser-specific subclasses
- `WebPagePlaywright` (`WebPage`, abstract) - optional Playwright backend
  (extra `playwright`) with `profile=` (local persistent contexts) / `node=`
  (Hub routing) / `storage_state=` / `context_options=` support;
  `WebPagePlaywrightChromium` / `WebPagePlaywrightFirefox` /
  `WebPagePlaywrightWebKit` are thin browser-specific subclasses.
  Also provides `RequestEntry` / `CaptureSession` for network capture,
  and `save_storage_state()` for client-owned persistence.

All Selenium/Playwright browser classes are context managers; state
validation goes through `_ensure_open()`.

### File handling

- `HTTPSessionMixin` owns the backend-independent HTTP session lifecycle,
  headers, cookies, and default User-Agent handling. `RequestsMixin` subclasses
  it to supply a requests session factory; `WebFile`, `HlsFile`, and
  `WebPageRequests` use `RequestsMixin`, while `WebPageCurlCffi` uses
  `HTTPSessionMixin` directly. Cookies are stored canonically as a
  `pyscraper.cookies.CookieJar` (attributes such as
  domain/path/secure/expires/host-only are retained) and converted to/from
  requests, Selenium and Playwright formats at the edges. Every canonical
  `Cookie` requires a domain scope; there is no "send everywhere" cookie in
  the internal model. Plain mappings are accepted only at API boundaries and
  are bound to the request URL (or an explicit domain) as host-only cookies;
  non-empty mappings without a URL/domain are rejected (empty mappings produce
  an empty jar). Response cookies are harvested back into the jar so it can be
  passed to a later acquisition. `cookies` returns a detached canonical
  `CookieJar` copy (preserving attributes and multiple scopes); use
  `cookies.get_dict()` only for a lossy name/value view. Plain mappings are
  accepted at construction time, not for post-initialization mutation.
  `cookies/model.py` keeps the canonical model free of backend imports;
  backend-independent Set-Cookie metadata parsing and attribute marking live in
  `cookies/http_headers.py`, and requests-specific jar conversion and
  prepared-request host-only policy live in `cookies/requests_adapter.py`. Cookie
  storage, expiry, insertion, deletion, and send policy stay with the
  transport (requests, curl_cffi/libcurl, browsers); pyscraper harvests cookies
  from their stores and preserves attributes such as HttpOnly/SameSite on
  existing cookies. Plain wrapper mappings cannot retain attributes; custom
  wrappers pass an explicit `CookieStore` to `sync_response_cookies()` (never
  installed implicitly). `apply_cookie_jar(session, cookies, url=...)` is the
  public storage-only helper. `adopt_cookie_policy(session)` explicitly adopts an
  external `requests.Session`, preserving its class, cookie container identity,
  custom request preparation, and ownership; `create_requests_session()`
  exposes `response_class` / adapter extension points while
  `create_curl_cffi_session()` is a thin native curl_cffi factory.
  Exception translators are explicit `exception_translator=` constructor
  arguments on HTTP `WebPage` backends (requests / curl_cffi) and `WebFile`
  (not Selenium/Playwright). Sessions created and owned by pyscraper apply
  `HostOnlyCookiePolicy` when preparing each requests request; for curl_cffi,
  request/redirect/cookie matching is delegated to curl_cffi/libcurl and
  pyscraper only maintains the canonical jar and response attributes. Owned
  curl_cffi sessions also avoid injecting the default User-Agent when
  `impersonate=` is active so impersonation headers are not overridden.
  Sessions supplied through `session=` without `adopt_cookie_policy()` remain
  borrowed transport: pyscraper reads and writes their cookies without
  replacing `prepare_request`, changing their cookie policy, or guaranteeing
  outbound host-only enforcement.
- `WebFile` (`WebFileMixin`, `RequestsMixin`, `FileIOBase`) handles
  downloads with range requests, progress callbacks, and seek support.
- `HlsFile` (`HlsFileMixin`, `RequestsMixin`, `FileIOBase`) reuses the
  `WebFile` machinery for HLS segments (`HlsFileMixin` extends
  `WebFileMixin`); it is not a subclass of `WebFile`. Playlist retrieval is
  replaceable through `_web_file_class` / `_make_playlist_file()` or the
  lower-level `_fetch_playlist()` hook without duplicating variant selection
  or cookie merging. Custom fetch hooks own cookie collection when they raise.
  `clear_cache()` clears cached properties defined anywhere in the MRO.
- Temporary paths are canonical `temp_file` / `temp_directory` properties
  with call-local (non-mutating) overrides. `HlsFile` builds segment
  `WebFile`s from the resolved directory rather than the cached
  `web_files`, so a prior `exists()` cannot pin a stale directory, and it
  validates `temp_directory` before `shutil.rmtree`. The final move uses
  `shutil.move`. See the [Downloading Guide](downloading.md) for the
  defaults, override and cleanup contract, safety guard, and
  `Content-Disposition` rules.
- `utils.py` provides `CachedGenerator` / `LazyList` for lazy evaluation
  of large element and segment collections.

### Cookie API and extension points

Cookies are configured at construction time. A plain `{name: value}` mapping
is bound to an HTTP(S) request URL as host-only cookies; non-HTTP URLs and
non-empty mappings without a domain/URL are rejected. A `CookieJar` preserves
domain, path, host-only, `Secure`, `HttpOnly`, `SameSite`, and expiry
attributes. `cookies` returns a detached canonical `CookieJar` copy;
`cookies.get_dict()` is a lossy name/value convenience view. Post-initialization
setters, `cookie_jar` accessors, and live dict views are intentionally not part
of the API.

Session factories and extension points are explicit:

```python
from pyscraper import (
    CookieStore,
    adopt_cookie_policy,
    create_curl_cffi_session,
    create_requests_session,
    mark_cookie_attributes,
    sync_response_cookies,
)

adopt_cookie_policy(external_requests_session)
session = create_requests_session(response_class=MyResponse)
curl_session = create_curl_cffi_session(impersonate="chrome124")
mark_cookie_attributes(response, session.cookies)
# Custom wrappers may pass an explicit CookieStore:
# sync_response_cookies(wrapper, response, store=my_store)
```

`adopt_cookie_policy()` accepts requests sessions without domainless cookies;
`create_requests_session()` exposes `response_class` / adapter factories, while
`create_curl_cffi_session()` delegates to native curl_cffi options.
`mark_cookie_attributes()` and `sync_response_cookies()` only preserve
attributes on cookies already stored by the transport. HTTP `WebPage` backends
and `WebFile` accept an explicit `exception_translator(exc, default)` callback;
Selenium and Playwright do not.

## Design decisions

### Two-tier test classification

Unit tests (mocked, fast, offline) run by default; integration tests
(real network/browsers, slow) are opt-in via `@pytest.mark.integration`.
Rationale: fast feedback during development with production compatibility
verified before releases. See [testing.md](testing.md).

### Mock everything by default

Autouse fixtures in `tests/conftest.py` mock HTTP, FFmpeg, user-agent
generation, and curl for non-integration tests. Rationale: speed,
offline capability, and reproducibility.

### Grid/Hub routing via capabilities

- Selenium: the client forwards `node=` as the `pyscraper:node` Grid
  capability; nodes declare matching stereotypes so the distributor
  routes sessions to the node hosting the requested persistent profile.
- Playwright: `servers/playwright_hub.py` keeps a node registry and
  relays `launch-server` websocket connections; nodes are stateless and
  interchangeable, persistence is client-owned via `storage_state`, and
  the Hub is fail-closed (unknown requests are rejected, never
  misrouted). Selenium keeps node-owned profiles; the ownership models
  are deliberately separated.
- Rationale: fixed profiles live on specific nodes, so Selenium routing
  must be explicit rather than load-balanced; Playwright sessions are
  disposable, so the Hub stays a simple relay. See [operations.md](operations.md).

### Console and session managers

`console` (dedicated `Dockerfile.console` image) is the single browser
entry point: tile overview, single-browser views (`/view/<id>`), raw noVNC
(`/vnc/<id>/`), and `/api/` proxies to the session managers. It is
registry-driven: at start `console/entrypoint.sh` validates
`console/config.yaml` with `console/generate.jq` (jq) and renders the
nginx config (`/etc/nginx/conf.d/console.conf`) and the UI's target list
(`/run/console/config.json`, served at `<base>/config.json`);
`/etc/resolv.conf` supplies the resolver. The registry carries `ui`
(columns / group_by), optional root `context_options` (Playwright context
defaults merged per target), and `targets` with `label`, `framework`,
`browser`, optional `node`/`group`, `storage_state.states`, and `novnc`
upstreams.
`servers/playwright_session_manager.py` (open/close/save via the Hub
relay, one owner thread per session, `storage_state` load/save, plus the
`states` id resource; `context_options` is passed to `new_context`) and
`servers/selenium_session_manager.py` (open/close via the Grid REST API,
no state restore) are
both FastAPI apps (Pydantic validation, `422` on invalid bodies,
auto-generated `/openapi.json` + `/docs`), published alongside the
console. The browser target field is `browser` (renamed from `target` in
v2.0.0). The Hub
registry and the node's Python wrapper stay stdlib-only (the node image
also ships Playwright). State files live in the
`session-states` compose volume shared with the host. No auth (closed
compose network, local dev use).

### Trust boundary: closed network, trusted clients

The console stack assumes a closed compose network and trusted
clients. Consequences, decided deliberately and not to be re-litigated
in review without new threat information:

- Error details are returned verbatim (`str(exc)` in `{"detail"}`) and
  reflected validation input is Starlette's default (untruncated).
  No fixed-message substitution, no truncation helpers, no body-size
  cap on client requests.
- `<base>/config.json` is served unauthenticated: it exposes the
  registry's target metadata, including storage-state labels/prefill URLs
  and resolved `context_options` (`extra_http_headers` values included).
  Do not put secrets (tokens, `Authorization`, `Cookie`) in
  `states[].url` or `context_options.extra_http_headers`.
- There is no `?force` escape hatch. Restarting the owning manager
  container only discards the in-memory handle; the Grid session or
  node-side browser is NOT released by that restart and must be cleaned
  up separately (see the recovery note in [operations.md](operations.md)).
- Prior reflection-hardening work (custom 422 handler, `_safe_str`,
  `_truncate_*`, 413 middleware, `?force`) was removed for this
  reason. Future review findings of the form "unbounded reflection"
  should be closed by pointing here unless the trust assumption
  changes.

### Error model

`pyscraper.errors.PyscraperError` is the common base class for the
`WebPage*` / `WebFile*` / `HlsFile*` families, so callers can catch
failures cross-cutting with a single `except PyscraperError`.
`WebPageBrowserError` is the unified generic browser automation failure.

- Browser backends translate automation failures into `WebPage*` errors
  at the public boundary (`open`, `click`, `wait`, navigation, scripts,
  property reads such as `html` / `cookies` / `user_agent` / `url`, and
  `dump`): `NoSuchElement` / `Timeout` where applicable, click
  interception and stale references (Selenium), and anything else as
  `WebPageBrowserError`. Playwright `TimeoutError` maps to
  `WebPageTimeoutError` by type, never by message. Callers catch
  `WebPageError` without naming Selenium or Playwright exceptions. The
  original cause is preserved via `__cause__` and the message is kept
  (`raise X(e) from e`).
- HTTP backends translate connection failures into `WebPageConnectionError`
  (`WebPageRequests`, `WebPageCurlCffi`, `WebPageCurl`) without changing
  success semantics: the HTTP page backends still have no `raise_for_status`,
  so non-2xx responses remain successful fetches. Invalid URLs and redirect
  loops are wrapped too, so no `except ValueError` is needed for fetch
  failures. `WebPageCurlCffi` maps curl_cffi connection/proxy failures to
  `WebPageConnectionError`, timeouts to `WebPageTimeoutError`, and other
  request failures to `WebPageError`. Curl decode failures surface as
  `WebPageError`.
- `WebFile` maps `requests` / `urllib3` residue to `WebFile*` errors the
  same way. It declares `urllib3>=2.8.0,<3` directly: 2.8.0 is the first
  release with every published advisory fixed, 1.26 is EOL, and the
  tests cover the 2.x-only `NameResolutionError`; the `<3` cap matches
  requests' own constraint. `open_response()` keeps the request-side
  mapping (connection → `WebFileConnectionError`, timeout →
  `WebFileTimeoutError`, other `RequestException` → `WebFileError`).
  `read()` narrows its `urllib3` mapping by category:
  `NewConnectionError` (which covers
  `NameResolutionError`), `ProtocolError`, `MaxRetryError`, `SSLError`,
  `ProxyError`, `IncompleteRead`, and `InvalidChunkLength` become
  `WebFileConnectionError`; the `TimeoutError` family becomes
  `WebFileTimeoutError`; everything else (`ResponseNotChunked`,
  `DecodeError`, other `HTTPError` such as `PoolError` or
  `LocationValueError`) becomes the base `WebFileError`. The
  `NewConnectionError` case is matched before `TimeoutError` because it is
  itself a `TimeoutError` (via `ConnectTimeoutError`), and
  `ResponseNotChunked` is matched before `ProtocolError` because it
  subclasses it. `ResponseNotChunked` is response-format misuse (also a
  `ValueError`), so it is deliberately not classified as a connection
  failure. Exceptions outside the `urllib3.exceptions.HTTPError` hierarchy
  propagate unchanged.
- `WebFile.size` uses the `Content-Range` complete-length when present,
  otherwise `Content-Length`. It wraps a malformed non-integer or negative
  header in `WebFileError`, with the original `ValueError` preserved as
  `__cause__` for non-integers. Response headers are server-origin, so
  this is not covered by the programmer-error rule below. A missing or
  blank `Content-Length`, a blank `Content-Range`, a 206 response without
  `Content-Range` (its `Content-Length` is only the partial body length),
  and a complete-length of `*` (unknown, per RFC 9110) yield `None`.
  `download()` rejects an initial 206 response whose total size is unknown
  rather than saving a partial body as the complete file.
- `HlsFile` maps playlist decode and ffmpeg merge failures
  to `HlsFileError`. An HTTP 200 response with an empty playlist also
  raises `HlsFileError` (HTTP failures such as 404 still surface as the
  inner `WebFile*` error). Segment download failures propagate as
  `WebFile*` errors carrying their own `status_code`.
- `WebPageRequests.exists()` and `WebPageCurlCffi.exists()` are the
  page-family reachability checks: they use a GET when the page is not open
  (and close it again), leave an already-open response intact, return
  `True` for 2xx/3xx and `False` for 4xx, raise `WebPageError` with
  `status_code` for 5xx, and let connection/timeout failures propagate. This
  mirrors `WebFile.exists()` (4xx only maps to `False`; other failures
  surface). They are reachability checks, not validity checks.
  `WebPageSelenium*`, `WebPagePlaywright*`, and `WebPageCurl` do not expose
  an HTTP status, so they intentionally have no `exists()`; inspect the
  expected content instead. `WebFile.exists()` / `HlsFile.exists()` keep
  their own contract (first resource only, 4xx maps to `False`).
- HTTP-origin failures carry `status_code` on the exception (client and
  server errors). Non-HTTP failures (browser interaction, connection
  errors, timeouts, HLS-level errors) leave it as `None`.
- Deliberately not wrapped: caller-side programmer errors (`ValueError` /
  `TypeError` / `NotImplementedError` passed as arguments, argument
  guards, `_ensure_open`, `Response is not opened`), local filesystem
  failures (`OSError` from `mkdir` / `shutil.move` / `rmtree`), and the
  `RemoteDisconnected` retry policy. Malformed response headers are not
  caller errors and are wrapped as described above. No automatic
  transient/permanent classification is performed; callers branch on the
  exception type and `status_code` themselves.

### Version from Git tags

The version is resolved by setuptools-scm from `vX.Y.Z` tags at build
time and exposed as `pyscraper.__version__`; it is never written to
source files. See [development.md](development.md) for the release
procedure.
