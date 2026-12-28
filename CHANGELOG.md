# Changelog

All notable changes to this project are documented in this file. The format is
based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this
project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).
Sections are numbered by version without dates; the release date is the Git
tag.

## [6.0.2]

### Changed

- Owned `pyscraper.session.requests.Session` and
  `pyscraper.session.curl_cffi.Session` instances now initialize a random
  desktop `User-Agent` instead of sending the transport default. Explicit
  `User-Agent` headers remain authoritative, and curl_cffi sessions keep
  `impersonate=` headers and TLS fingerprints aligned.
- `HTTPSessionLifecycleMixin.open_session()` no longer overwrites or
  double-injects the default `User-Agent` for owned sessions; borrowed
  sessions still receive the default only when they have no `User-Agent`
  header.
- Shared desktop User-Agent generation and case-insensitive header helpers live
  in `pyscraper.session.user_agent` and `pyscraper.session.headers`.

## [6.0.0]

### Added

- Typed HTTP transport and response exception hierarchies for `WebPage`
  (`WebPageRequestError`, `WebPageConnectionError`, `WebPageSSLError`,
  `WebPageProxyError`, `WebPageRequestTimeoutError`,
  `WebPageConnectTimeoutError`, `WebPageReadTimeoutError`,
  `WebPageRedirectError`, `WebPageResponseError`, `WebPageClientError`,
  `WebPageServerError`) and the matching `WebFile*` types. Existing
  `*ConnectionError` and `*Error` catches remain compatible for SSL and proxy
  failures. Request timeouts now derive from `*RequestTimeoutError` under
  `*RequestError`, not from `*ConnectionError`.
- `WebPage.raise_for_status()` / `WebFile.raise_for_status()` and constructor
  `raise_for_status=` options. `WebPage` defaults to `False` to preserve
  existing non-2xx success behavior; `WebFile` defaults to `True` to preserve
  its existing automatic HTTP status check. Automatic checks close failed open
  responses and owned sessions.
- Top-level `pyscraper.WebPage` exposes the standard requests backend alongside
  `pyscraper.WebFile`. The concrete backend remains
  `pyscraper.webpage.requests.WebPage`, while `pyscraper.webpage.WebPage` stays
  the abstract base class.

### Changed

- `WebPage*` exception definitions moved from `pyscraper.webpage.base` to
  `pyscraper.webpage.errors`. They remain exported from `pyscraper.webpage`;
  family base errors remain exported from `pyscraper`. Direct imports from the
  internal `pyscraper.webpage.base` module are no longer supported.
- `WebPage.exists()` / `WebFile.exists()` are simple reachability checks
  independent of automatic status checking: 2xx/3xx responses return `True`,
  and 4xx/5xx responses return `False`. Previously 5xx responses raised
  `WebPageError` / `WebFileServerError`; use `open()` and
  `raise_for_status()` when status details or exceptions are needed.

### Removed

- Removed exception translator APIs: `ExceptionTranslator`,
  `ExceptionTranslatedSession`, `compose_exception_translators()`,
  `adopt_exception_translator()`, and the `exception_translator=` argument on
  `WebPage`, `WebFile`, `HlsFile`, and owned session constructors. Built-in
  typed exception translation replaces them; map to application-specific
  exceptions in caller code.
- Removed the `create_requests_session()` and `create_curl_cffi_session()`
  factories. Construct `pyscraper.session.requests.Session` and
  `pyscraper.session.curl_cffi.Session` directly; configure headers with
  `session.headers.update()` and initial cookies with `apply_cookie_jar()`.
- Removed `adopt_cookie_policy()`. Externally supplied `requests.Session`
  objects remain borrowed transports with their own cookie policy (including
  `apply_cookie_jar()` writes, which do not install host-only enforcement); use
  `pyscraper.session.requests.Session` for pyscraper's host-only cookie policy.
- Reduced top-level `pyscraper` exports: session cookie helpers
  (`apply_cookie_jar`, `read_session_cookie_jar`,
  `UnsupportedCookieSessionError`) are available from `pyscraper.session`, and
  detailed `WebPage*` / `WebFile*` errors are imported from `pyscraper.webpage`
  / `pyscraper.webfile`. Family error bases and `PyscraperError` remain
  top-level.
- Removed the unused `HEADERS` constant and `pyscraper.constants` module.
- Removed the public `HostOnlyRequestsCookieJar` export;
  `CookieJar.to_requests_jar()` still returns a requests jar configured with
  the internal host-only policy.
- Removed the public `HostOnlyCookiePolicy` export; it remains internal to
  cookie conversions and owned requests sessions.
- Removed the public `transform_session_cookie_jar()` and
  `SessionCookieMixin.transform_cookie_jar()` APIs; `apply_cookie_jar()` remains
  the public replacement helper.
- Renamed `pyscraper.cookies.requests_adapter` to
  `pyscraper.cookies.requests`.
- Removed compatibility aliases and shims: `WebPageRequests`, `WebPageCurl`,
  `WebPageCurlCffi`, `WebPageSelenium*`, `WebPagePlaywright*`,
  `PyscraperRequestsSession`, `PyscraperCurlCffiSession`, top-level
  `CaptureSession` / `RequestEntry`, deprecated helper re-exports, and the
  `pyscraper.requests`, `pyscraper.sessions`, `pyscraper.http_session`, and
  `pyscraper.cookies.session_store` modules. The Selenium and Playwright
  packages no longer re-export base/element/error/helper names or define
  `__all__` aliases; import those names from `selenium.base`,
  `playwright.base`, and the variant submodules. Use canonical module imports
  and public package exports.
- Removed legacy structural cookie-container fallback support
  (`pyscraper.cookies.legacy_containers` and `allow_legacy`). Page/file cookie
  synchronization now supports only known `requests` / `curl_cffi` sessions and
  raises `UnsupportedCookieSessionError` for unsupported sessions.
- Removed `HttpOnly` / `SameSite` management from the canonical cookie model
  and browser cookie conversions, along with the response-cookie metadata APIs
  (`CookieStore`, `ResponseCookie`, `parse_response_cookies`,
  `mark_cookie_attributes`, `sync_response_cookies`, `SameSite`). Cookie
  attributes beyond name/value/domain/path/host-only/secure/expiry stay with
  the transport or browser.
- Moved session-oriented `apply_cookie_jar`, `read_session_cookie_jar`, and
  `UnsupportedCookieSessionError` out of `pyscraper.cookies`; they are exported
  from `pyscraper.session` and `pyscraper.session.cookies`. Removed internal
  modules `pyscraper.cookies.store` and `pyscraper.cookies.http_headers`.

## [5.2.0]

### Added

- `ExceptionTranslatedSession` provides a non-owning exception-translation
  boundary for direct HTTP session calls. It works around both pyscraper-owned
  and external `requests` / `curl_cffi` sessions and exposes read-only
  `session` and `exception_translator` properties plus standard HTTP methods
  without proxying session state or lifecycle operations.
- `compose_exception_translators()` composes translator callbacks with
  first-match priority while preserving the shared original exception and
  default.

### Deprecated

- `adopt_exception_translator()` and the `exception_translator=` arguments on
  owned session constructors and session factories now emit
  `DeprecationWarning`. Use `ExceptionTranslatedSession` for new code. The
  compatibility APIs remain functional; the `exception_translator=` arguments
  on `WebPage`, `WebFile`, and `HlsFile` are not deprecated.

## [5.1.0]

### Changed

- Moved HTTP session implementations into the `pyscraper.session` package.
  Owned transport classes are now `pyscraper.session.requests.Session` and
  `pyscraper.session.curl_cffi.Session`; the latter is a regular subclass of
  `curl_cffi.requests.Session`. Direct construction is the standard class API,
  while `create_requests_session()` / `create_curl_cffi_session()` remain
  convenience factories for setup and extension options. Consumer-side
  canonical cookie and bound-session state moved out of the session mixin into
  a dedicated session-layer state object. The remaining lifecycle/header mixin
  moved to `pyscraper.session.lifecycle.HTTPSessionLifecycleMixin`; page/file
  lifecycle behavior is unchanged.
- Split the Selenium and Playwright backends into variant subpackages. Each
  variant submodule exposes its canonical class as `WebPage`
  (`pyscraper.webpage.selenium.firefox.WebPage`,
  `pyscraper.webpage.selenium.chrome.WebPage`,
  `pyscraper.webpage.playwright.chromium.WebPage`,
  `pyscraper.webpage.playwright.firefox.WebPage`, and
  `pyscraper.webpage.playwright.webkit.WebPage`). Base classes are
  `pyscraper.webpage.selenium.base.SeleniumWebPage` and
  `pyscraper.webpage.playwright.base.PlaywrightWebPage`. Existing
  `pyscraper.webpage.selenium` / `pyscraper.webpage.playwright` legacy names
  and top-level browser exports remain aliases to the same classes, and
  optional browser dependencies remain lazily imported from the top level.
  Legacy backend class names and top-level/package exports
  (`WebPageRequests`, `WebPageCurl`, `WebPageCurlCffi`, `WebPageSelenium*`,
  `WebPagePlaywright*`) remain supported compatibility aliases to the
  canonical `WebPage` classes.
- `SessionCookieMixin` is imported from `pyscraper.session.cookies` instead of
  `pyscraper` or `pyscraper.session`. `CaptureSession` and `RequestEntry` are
  canonically imported from `pyscraper.webpage.playwright.base`; their legacy
  top-level exports remain deprecated compatibility aliases. Selenium and
  Playwright package `__all__` exports contain only compatibility aliases; base
  classes, element classes, and capture helpers remain available from their
  `base` modules (package attributes outside `__all__` are internal and not
  public exports).

### Deprecated

- `pyscraper.http_session` is a deprecated compatibility shim for
  `pyscraper.session.lifecycle`; its `HTTPSessionMixin` name remains an alias
  for `HTTPSessionLifecycleMixin`. Use
  `pyscraper.session.lifecycle.HTTPSessionLifecycleMixin` instead.
- Top-level `pyscraper.CaptureSession` and `pyscraper.RequestEntry` are
  deprecated compatibility aliases; use
  `pyscraper.webpage.playwright.base` instead.
- Package-level compatibility re-exports in `pyscraper.webfile`,
  `pyscraper.hlsfile`, `pyscraper.webpage.base`, and `pyscraper.webpage`, plus
  the `pyscraper.cookies.session_store` module, are deprecated and emit
  `DeprecationWarning` when accessed. Use the canonical public names or the
  internal submodule paths documented in the architecture guide; these
  compatibility layers will be removed in a future major release.
- `PyscraperRequestsSession` and `PyscraperCurlCffiSession` are deprecated
  aliases for `pyscraper.session.requests.Session` and
  `pyscraper.session.curl_cffi.Session`. Accessing the old names from the
  canonical namespaces emits `DeprecationWarning`.
- `pyscraper.requests` and `pyscraper.sessions` are compatibility shims that
  emit `DeprecationWarning` on module import. Their legacy class attributes do
  not add a second warning. Use `pyscraper.session.requests` and
  `pyscraper.session` respectively. Old paths and class aliases will be removed
  in a future major release.

### Fixed

- Request headers are now merged case-insensitively into session header
  containers. Applying `request_headers` removes same-name keys differing only
  by case before `update()`, preserving unrelated headers, container identity,
  and normal mapping access for owned and external sessions. Effective header
  reads and default User-Agent detection use the same case-insensitive rules.

### Added

- Added the public `ExceptionTranslator` callback type and
  `adopt_exception_translator()` for raw requests/curl_cffi sessions, plus
  optional `exception_translator=` on session factories and owned session
  constructors. Session translators wrap and preserve the current
  `session.request`, receive `(exc, None)`, and are idempotently updated.
- `WebFile` / `HlsFile` status handling now passes any exception raised by
  `response.raise_for_status()` (including custom Response subclasses) to
  `exception_translator`; standard `requests.HTTPError` default status
  mapping is unchanged when the translator returns `None`.
- Added session-owned cookie access: `SessionCookieMixin` provides
  `read_cookie_jar()` / `transform_cookie_jar()` on
  `pyscraper.session.requests.Session` and
  `pyscraper.session.curl_cffi.Session`, while public
  `read_session_cookie_jar()` / `transform_session_cookie_jar()` helpers cover
  known external requests and curl_cffi sessions. Updates hold the transport
  cookie lock, preserve container identity and cookie attributes, and restore
  the previous cookies on write failure.
- `coerce_cookie_jar()` and `apply_cookie_jar()` now recognize stdlib-compatible
  `.jar` containers such as curl_cffi `Cookies` and preserve their cookie
  attributes instead of treating them as plain mappings.

## [5.0.0]

### Added

- Added public session helpers: `adopt_cookie_policy(session)` explicitly adopts an
  external `requests.Session` while preserving its class, cookie container,
  custom request preparation, and ownership, and installs pyscraper's
  host-only requests cookie policy plus response-attribute marking.
  `create_requests_session()` exposes `response_class` / adapter extension
  points; `create_curl_cffi_session()` is a thin native curl_cffi factory.
  Exception translators are explicit `exception_translator=` arguments on
  HTTP `WebPage` backends (requests / curl_cffi), `WebFile`, and `HlsFile`
  (covering HTTP request/status/read translation and HLS resource requests;
  not Selenium/Playwright).
- Added public response-cookie metadata helpers: `parse_response_cookies()`,
  `mark_cookie_attributes()`, `sync_response_cookies()`, and the explicit
  `CookieStore` protocol. They synchronize attributes on cookies already
  stored by the transport (including clearing attributes absent from the
  latest response); cookie creation, expiry, deletion, and domain/path policy
  remain with requests, curl_cffi/libcurl, and browsers.


### Changed

- Simplified transport errors: HTTP/page/download request and read timeouts now
  surface as `WebPageConnectionError` / `WebFileConnectionError` (with the
  timeout preserved as `__cause__`); `WebPageTimeoutError` is reserved for
  browser interaction timeouts, and `WebFileTimeoutError` was removed.
- Simplified page/file contracts: assigning `WebPage.url` while open raises
  `WebPageError` instead of implicitly refetching, `headers` always returns a
  detached copy, borrowed `session=` objects survive `close()` and are reused,
  `dump()` always returns `list[Path]`, and `download()` always returns the
  final `Path`. `adopt_cookie_policy()` no longer takes a `backend=` argument.
- Playwright `profile=` and `storage_state=` are mutually exclusive; `profile=`
  is rejected for remote connections. Element `wait()`/`scroll()` are scoped to
  the element, and `switch()` / `switch_to_frame()` are temporary frame-scope
  context managers. Selenium and Playwright base classes are abstract.
- Renamed file naming APIs to use snake_case consistently:
  `filename`/`filestem`/`filesuffix` → `file_name`/`file_stem`/`file_suffix`
  on `WebFile`, `HlsFile`, and `download()`, and `dump(filestem=...)` /
  `dump_html(..., filestem=...)` → `dump(file_stem=...)` /
  `dump_html(..., file_stem=...)`. `get_filename()` /
  `get_filename_from_url()` became `get_file_name()` /
  `get_file_name_from_url()`, and `HlsFile.m3u8_content_filename` became
  `m3u8_content_file_name`. `WebFile` / `HlsFile.filepath` became `file_path`.
- Removed `WebPage`'s `params_encoding` argument and the
  `WebPageElement.attr` / `attrib` aliases (`attributes` remains).
- Removed production-unused helpers `CachedGenerator`, `cached_generator`,
  `LazyList`, and the `CookieJar.from_requests()` alias.
- Unified requests cookie-policy helpers between `PyscraperRequestsSession` and
  `adopt_cookie_policy()`; `create_requests_session()` now returns a
  `PyscraperRequestsSession` by default. Cookie storage helpers are exported
  consistently from `pyscraper.cookies`.
- Frame-scoped Playwright navigation/history/reload, viewport/screenshot
  capture, and network capture now use the root page while DOM operations
  follow the active frame. `WebFile.seek()` applies its `Range` header per
  request and preserves configured headers; Selenium frame scopes skip
  restoration after driver replacement.
- Playwright persistent contexts now apply `context_options`; remote browser
  URLs accept only `ws://`/`wss://`; `capture()` requires an open page. Its
  constructor positional order now matches the common `(url, params, encoding,
  cookies, ...)` order.
- Selenium Firefox/Chrome now share constructor argument order and apply proxy
  environment variables consistently to local and Grid sessions. The legacy
  `SELENIUM_FIREFOX_PROFILE` / `SELENIUM_CHROME_PROFILE` fallbacks and
  `cookies_file=` / `set_cookies_from_file()` were removed.
- `HlsFile` accepts `timeout` / `exception_translator` and propagates
  transport settings to playlist and resource requests, creates the output
  directory, wraps playlist parse failures as `HlsFileError`, and documents
  scratch reuse on retries as an implementation detail. Custom
  `_web_file_class` implementations must now accept `timeout` and
  `exception_translator` keyword arguments (or `**kwargs`).
- Moved Selenium and Playwright out of core `install_requires` into optional
  extras `[selenium]` and `[playwright]`; top-level backend exports are loaded
  lazily and missing extras raise install hints. `pip install pyscraper` no
  longer installs browser backends.
- Moved HLS dependencies (`ffmpy`, `m3u8`) into the optional `[hls]` extra;
  `HlsFile` and `HlsFileError` are lazy exports and missing extras raise an
  installation hint. `pip install "pyscraper[hls]"` and an `ffmpeg` executable
  on `PATH` are required for HLS downloads. HTTP and file features remain core.
- The canonical `Cookie` model now always has a domain scope; the legacy
  unscoped "send everywhere" cookie state and its helpers were removed. Plain
  mapping cookies are accepted at API boundaries and bound to the request URL
  (or an explicit domain) as host-only cookies; non-empty mapping inputs
  without a URL/domain are rejected (empty mappings produce an empty jar), and
  domainless stdlib/requests cookies bind to a supplied URL/domain or raise.
  Cookies with the same name, domain, and path replace each other regardless
  of host-only status. `PyscraperRequestsSession` is the public requests
  session, and `HostOnlyRequestsCookieJar` replaces the former
  `ScopedRequestsCookieJar` without a compatibility alias.
- Reorganized webpage backends under the `pyscraper.webpage` package
  (`pyscraper.webpage.requests`, `.curl`, `.curl_cffi`, `.selenium`,
  `.playwright`, `.http`, `.base`) and renamed the canonical cookie module to
  `pyscraper.cookies.model`. Top-level `from pyscraper import ...` imports
  remain unchanged, but the old submodule paths (`pyscraper.webpage_*`,
  `pyscraper.cookies.core`) were removed without compatibility shims. Class
  `__module__` values follow the new paths, which matters for pickled class
  references.
- Removed backward-compatibility aliases: `WebPageChrome`,
  `WebPageFirefox`, `WebPageWebDriverError`, `WebFile.tempfile`,
  `_mark_cookie_attributes_from_response`, and the `user_data_dir=` alias for
  browser `profile=`.
- `WebPageCurlCffi` no longer reimplements redirect handling or per-hop cookie
  selection; curl_cffi/libcurl owns those behaviors, while pyscraper converts
  the canonical jar and preserves attributes of cookies already stored by the
  transport. Response metadata parsing rejects cross-host and single-label
  `Set-Cookie: Domain=` values except exact-host labels such as `localhost`.
- `cookies` now returns a detached canonical `CookieJar` copy instead of a
  dict-like live view; use `cookies.get_dict()` for a lossy name/value view.
  Mapping cookies remain accepted by constructors, but post-initialization
  setters and live mutation (`cookies = {...}`, `request_cookies`, `cookie_jar`,
  `CookieDict`) were removed.

### Fixed

- Fixed Playwright persistent-context shutdown to always release its browser
  handle, and translated `save_storage_state()` Playwright errors like other
  public browser operations.
- Reworked HTTP page encoding resolution around explicit `encoding`, BOM,
  strict `Content-Type` charset parsing, XML/meta document declarations,
  cached apparent/backend encoding, and UTF-8 fallback. Encoding names are
  normalized to valid text codecs (including endian-specific UTF codecs), and
  serialization falls back to UTF-8 when lxml lacks a codec; unusable codecs
  fall back safely, BOM prefixes are stripped for explicit endian codecs,
  `html` and parsed HTML use the same encoding, decoy meta tags no longer
  override the charset, and XML declarations and whitespace-only HTML are
  handled safely. `merge_url_params()` now preserves existing bare/blank query
  values.
- Fixed `WebFile.seek()` to use a request-scoped `Range` header instead of
  mutating configured/session headers, validate 206/`Content-Range` responses,
  reject positive-offset seeks on non-identity `Content-Encoding` (including
  encoded Range responses), reset seek
  state on fresh opens and URL changes, close an existing response on repeated
  `open()`, restore the previous seek range on failure, and clear the response
  handle even if closing it fails; ignored parameters when inferring a suffix
  from `Content-Type`.
- Fixed `WebFile.download()` to resolve response-derived filenames before
  existence/temp-path checks and retain the resolved path across later
  `open()` / `exists()` calls for repeat calls and `unlink()`, reuse a
  complete-size `.part` file, treat
  `Content-Encoding: identity` as unencoded, avoid resuming encoded responses,
  reject partial encoded responses, and restart cleanly when a resume range is
  ignored or rejected with HTTP 416.
- Fixed HLS resource requests to inherit explicit request headers consistently
  with playlist requests; unified resource ordering so repeated init sections
  are emitted before their segments during reads, unreferenced `EXT-X-MAP`
  entries are ignored, repeated resources are downloaded once, short reads
  (including negative sizes) are handled within each resource, cache invalidation follows header/name
  changes, URL changes reset stream position, and borrowed session cookie
  deletions propagate on re-reads.
- Aligned Playwright `wait()` with Selenium's presence/attached semantics and
  stopped `timeout=0` from disabling Playwright's action wait; Selenium `html`
  and `dump()` now follow the active frame, preserve doctype, and guard missing
  document roots.
- Fixed the base parser's `inner_text` to include nested descendants,
  escaped text in `inner_html` / `get_innerhtml`, avoided double `lxml_html`
  evaluation, and excluded trailing tail text from outer `html` /
  `get_html` serialization.
- Centralized cookie expiry validation (`Cookie` rejects malformed,
  non-finite, or overflowing values) and made Playwright/Selenium loaders skip
  invalid entries (including negative infinity) instead of failing the whole
  load.
- Centralized Selenium/Playwright dump helpers and HLS cookie scope handling,
  removed duplicate Selenium browser constructors, and removed the private
  `_get_env_anycase` re-export from `pyscraper.webpage`.
- Added the `curl-cffi` extra to the App and Standalone Docker images and the
  `curl` executable to the App image, updated development/testing docs, and
  aligned Helm validation commands with CI.

## [4.2.0]

### Added

- Added the optional `WebPageCurlCffi` HTTP page backend using the
  `curl-cffi` extra (`pip install "pyscraper[curl-cffi]"`), with lazy loading
  and an installation hint when the extra is missing. It supports
  `impersonate=` and rejects combining `session=` with `impersonate=`.
- Owned `WebPageCurlCffi` sessions scope cookies per request and redirect hop
  using the canonical jar, enforce host-only, path, Secure, and expiry rules,
  preserve response cookie attributes including HttpOnly and SameSite, and
  strip `Authorization` / `Proxy-Authorization` on cross-origin redirects
  following `requests` rules. Supplied sessions remain borrowed transport.
- Added `apply_cookie_jar(session, cookies)` and
  `UnsupportedCookieSessionError` for updating session cookies while
  preserving scoped cookie attributes and the session's cookie container.
- Added `HlsFile` playlist retrieval extension hooks: `_web_file_class`,
  `_make_playlist_file()`, and `_fetch_playlist()`. `clear_cache()` now clears
  cached properties defined anywhere in the MRO, not only on the concrete
  class.

### Changed

- Reorganized the cookie implementation into the `pyscraper.cookies` package
  with backend-specific adapters while preserving public imports.
- Split shared HTTP session and HTTP page behavior into backend-independent
  `HTTPSessionMixin` and `WebPageHTTPMixin` mixins; `RequestsMixin` remains
  requests-specific and `WebPageCurlCffi` does not depend on it.

### Fixed

- Preserved scoped session cookie attributes when updating wrappers, jar-like
  objects, and writable mappings, and avoided replacing external session
  request preparation or cookie policy.
- Prevented owned HTTP sessions from overriding impersonation headers with the
  default User-Agent and from forwarding credentials across redirects to
  another origin.

## [4.1.0]

### Added

- Added `Cookie` and `CookieJar` in `pyscraper.cookies` with domain, path,
  secure, HttpOnly, SameSite, expiry, and host-only attributes, RFC 6265-style
  URL matching, and conversions for requests/`http.cookiejar`, Selenium, and
  Playwright cookie formats.
- Added `cookie_jar` accessors and `CookieDict` live compatibility views.
  The existing `cookies` and `request_cookies` interfaces continue to accept
  legacy mappings while preserving cookie attributes when a `CookieJar` is
  supplied.
- `WebFile`, `HlsFile`, `WebPageRequests`, Selenium, and Playwright backends
  now keep a `CookieJar` as their canonical cookie store and synchronize
  updates and deletions across sessions, browsers, and HLS resources.

### Changed

- Cookie matching now enforces host-only/domain, path, secure, and expiry
  rules, including host-only handling for requests sessions and browser
  navigation.
- Legacy `{name: value}` mappings remain unscoped fixed cookies for HTTP
  backends and are bound to the target URL for browser backends.

### Fixed

- Preserved cookie attributes across requests, Selenium, and Playwright
  instead of normalizing them to name/value dictionaries.
- Prevented cookies from being sent to unrelated hosts or subdomains, and
  kept external `requests.Session` instances intact when setting cookies,
  headers, or closing a session.
- Reflected browser-side cookie deletion and updates, including redirects,
  HttpOnly cookies, storage state, and Selenium cookie files.

## [4.0.0]

### Added

- Added a single `charts/pyscraper` Helm chart for Playwright, Selenium Grid,
  both session managers, and the browser console. A `nodes` map defines
  arbitrary browser nodes and Selenium profiles; console targets are generated
  from it. Chart and image versions follow the release tag, and Selenium image
  tags are configured independently.
- `WebPageSeleniumChrome` accepts `language=`, passed as `--lang`, matching
  `WebPageSeleniumFirefox`'s `language=` (`intl.accept_languages`).

### Changed

- Helm `images` is grouped by component (`console`, `playwright`, `selenium`).
  Every image entry has `registry`, `repository`, and `tag`. Empty pyscraper
  tags follow `appVersion`; upstream Selenium tags are explicit.
- Helm session-manager settings live under each framework
  (`selenium.sessionManager`, `playwright.sessionManager`).
- Session managers listen on uvicorn's default port 8000. The chart Services
  expose port 80, and the console addresses them by Service name; the
  per-manager `port` values and `*_SESSION_MANAGER_PORT` overrides were
  removed.
- The Helm console sets `CONSOLE_UPSTREAM_SUFFIX` to
  `.<namespace>.svc.<global.clusterDomain>` by default so nginx can resolve
  Service FQDNs without relying on Kubernetes search domains.
  `global.clusterDomain` defaults to `cluster.local`; override
  `console.upstreamSuffix` for a custom DNS setup.
- Helm browser node map keys are the Kubernetes Deployment/Service and
  console target identifiers (`selenium-chrome`, `playwright-firefox`, ...).
  The separate `name`/`console.id` fields were removed.
- Compose now has separate default and profile Selenium nodes.
  `selenium-chrome` / `selenium-firefox` use `pyscraper:node: default`, and
  `selenium-chrome-profile` / `selenium-firefox-profile` use the profile
  routing keys. The previous Compose `-node` service names are gone.
  Both profile and default targets are in the console registry,
  so `SELENIUM_NODE_CHROME_OPTIONS` / `SELENIUM_NODE_FIREFOX_OPTIONS` apply
  to either. Profile nodes supply their profile path in the node stereotype,
  so the Compose client service no longer sets `SELENIUM_*_PROFILE`.
  A one-shot `profile-volumes-init` checks the profile volume roots on each
  `up`, chowns them to 1200:1201 when needed, and exits 0; that status is
  expected.
- Selenium screen size is 1280x720 in both Helm and Compose. Compose sets
  `SE_NODE_MAX_SESSIONS=4` for default nodes and `1` for profile nodes, and
  gives every Playwright node a 2gb `/dev/shm`.
- Compose Playwright console targets set their `node` names (`chromium`,
  `firefox`, `webkit`).
- Helm console values keep the console's native casing for the `console.ui`
  pass-through block (snake_case), while chart-owned keys stay camelCase.
  Redundant `console.ui` defaults were removed; unset keys use the console
  defaults (`group_by: none`).
- Removed `console.targets`; console targets are generated from `nodes` only.
- `console.storageState` is now a boolean: `true`/unset auto-generates a state
  from the target id/label, and `false` disables it. Custom ids, labels, and
  URL prefill were removed.
- In the Helm chart, the stock Selenium profile nodes are disabled by
  default; enable them explicitly to create profile PVCs.
- Browser nodes and hubs run with one replica; their `replicas` values were
  removed. Add another node for capacity, and use `enabled: false` to remove a
  node. Browser nodes use `strategy: Recreate`. The Helm console `group`
  defaults to the browser.
- Node and hub display/timing settings are grouped: `screen.width/height`,
  `shm.sizeLimit`, `readinessProbe.*`, and `registration.*`. The Playwright
  session-manager screen size lives under `playwright.sessionManager.screen`.
  `selenium.sessionManager.chromeOptions` and `firefoxOptions` are YAML maps
  keyed by Selenium node value (for example `default` and `chrome-profile`).
- Selenium `chromeOptions` and `firefoxOptions` are empty by default; the
  chart no longer sets anti-automation flags, `--start-maximized`, or
  `--lang=ja-JP`. Configure per-node options explicitly; Playwright uses
  `console.contextOptions.locale`.
- Ingress `pathType` is passed through without chart-side validation, and the
  chart no longer enforces a relationship between `ingress.path` and
  `console.basePath`.
- Selenium nodes and both session managers now have readiness probes, and all
  Pods disable service-account token automounting.
- The session-manager images no longer install unused `curl`.
- Selenium profile PVCs now use `podSecurityContext.fsGroup` instead of a
  Helm root init container. `persistence.enabled` requires an fsGroup-capable
  storage class; the `profileInit` image was removed. Compose uses the
  one-shot `profile-volumes-init` instead because it has no fsGroup
  equivalent.
- Renamed the release workflow from `docker.yml` to `release.yml`. A `vX.Y.Z`
  tag now publishes the Docker images and, after the image and channel jobs
  succeed, the Helm chart in the same run.
- Helm proxy settings are configured directly with
  `global.proxy.httpProxy`, `global.proxy.httpsProxy`, and
  `global.proxy.noProxy`; the ConfigMap reference was removed.
  `global.timezone` now defaults to empty (no `TZ` env).

### Fixed

- The Helm chart now fails rendering only for values that would otherwise
  break silently: reserved node names, duplicate console routing tuples, a hub
  disabled while its nodes are enabled, wrong `framework`/`browser` pairs,
  framework-specific fields on the wrong node type, persistent Selenium nodes
  without `maxSessions: 1` or `podSecurityContext.fsGroup`, non-positive
  `maxSessions` / Selenium `screen` values, non-boolean
  `console.storageState`, and proxy settings missing
  `httpProxy`/`httpsProxy`.
  Null sub-maps are normalized, `playwright-session-states` is reserved to
  avoid a PVC name collision, and console config changes trigger a console
  rollout. Format, length, image, Ingress, probe, registration, and
  context-option values are left to Kubernetes, the console, and the session
  managers.
- Null node `enabled` values now use the default `true`, null
  `persistence.keep` retains the PVC, and an empty or null `shm.sizeLimit`
  falls back to `2Gi`. Per-node `console.contextOptions` that are not maps are
  passed to the console, which rejects them at startup instead of silently
  dropping them.
- `WebPageSeleniumChrome` now warns when `profile=` / `user_data_dir=` /
  `SELENIUM_CHROME_PROFILE` is combined with `node=`, because the client-side
  `--user-data-dir` may override the node-owned profile.

## [3.7.1]

### Changed

- Bumped the Selenium Grid images (`selenium/hub`, `selenium/node-chrome`,
  `selenium/node-firefox`) to 4.52.0 and renamed the Xvfb desktop overrides to
  the `SE_SCREEN_WIDTH` / `SE_SCREEN_HEIGHT` form used by current images. Node
  stereotypes, event-bus wiring, and noVNC settings are unchanged.

### Fixed

- `NO_PROXY` on its own no longer configures a browser proxy. The Selenium
  backend selected a manual proxy with no server (Firefox failed with a proxy
  resolution error) and Playwright rejected the resulting `{"bypass": ...}`
  context option. Both now treat a missing `HTTP_PROXY` / `HTTPS_PROXY` as "no
  proxy", matching curl and requests.

## [3.7.0]

### Changed

- Raised dependency floors and pins: `urllib3>=2.8.0,<3` (2.8.0 is the first
  release with every published urllib3 advisory fixed), `fastapi==0.162.2`
  (pulls `starlette` 1.x, which fixes the `StaticFiles` SSRF, missing Host
  header validation, and Range-header DoS advisories present in 0.48),
  `uvicorn==0.54.0`, and `playwright==1.64.1`. The `playwright` pin moves
  together with the Dockerfiles that build the client, node, and standalone
  images.
- Pinned the test tooling (`pytest`, `pytest-cov`, `pytest-mock`, and
  `pre-commit` in the Dev Container) instead of installing the latest release,
  bumped the ruff pre-commit hook to v0.17.4, and added Dependabot updates for
  `.pre-commit-config.yaml`.
- Published image tags are now immutable. `X.Y.Z` is written once per release,
  `X.Y` and `latest` move forward only (an older tag never moves them
  backwards), the `X.Y.Z-YYYYMMDD` snapshot tags are gone, and the weekly
  rebuild schedule was removed. Publishing happens only for a `vX.Y.Z` tag on
  the default branch. Builds write only `X.Y.Z`; a final job pushes `latest`
  and `X.Y` after every image of the release published, so a partial release
  leaves them untouched. Base-image security fixes ship through a patch
  release, and release tags must not be re-pushed or moved.
  **Migration:** pin image tags or digests instead of relying on `latest`
  moving weekly; no new date-suffixed tags are produced.

## [3.6.0]

### Added

- `WebPageRequests.exists()`: page reachability check for the HTTP
  backend. 2xx/3xx return `True`, 4xx return `False`, 5xx raise
  `WebPageError` with `status_code`, and connection/timeout failures
  propagate (same contract as `WebFile.exists()`). Browser and curl
  backends do not expose an HTTP status and stay without `exists()`.

### Changed

- `WebFile.read()` now classifies `urllib3` residue by category instead
  of treating every `HTTPError` as a connection failure: connection and
  mid-stream protocol errors keep `WebFileConnectionError`, the
  `TimeoutError` family (including `ConnectTimeoutError`, previously a
  connection error) maps to `WebFileTimeoutError`, and other errors
  (`ResponseNotChunked`, `DecodeError`, `PoolError`, ...) surface as the
  base `WebFileError`. Exceptions outside the
  `urllib3.exceptions.HTTPError` hierarchy propagate unchanged. Callers
  that caught `WebFileConnectionError` for every read failure should catch
  `WebFileError` instead.
- `WebFile.size` wraps a malformed `Content-Length` / `Content-Range`
  header in `WebFileError` instead of leaking `ValueError` (the original
  `ValueError` is chained for non-integers). A missing or blank
  `Content-Length`, a blank `Content-Range`, a 206 response without
  `Content-Range`, or a `Content-Range` with an unknown complete-length
  (`*`) yields `None`; negative values are malformed.
- `WebFile.download()` captures the expected total before a resume seek,
  so a 206 response with an unknown complete-length no longer causes a
  `TypeError` during size verification. An initial 206 response with an
  unknown total is rejected with `WebFileError` instead of saving a
  partial body as the complete file.
- Require `urllib3>=2.0,<3` (urllib3 1.26 is EOL and the tests cover the
  2.x-only `NameResolutionError`) and `requests>=2.33.1` (security floor
  covering CVE-2024-47081 and CVE-2026-25645). The `<3` cap matches
  requests' own urllib3 constraint.
- Compose lifecycle targets are host-only. `guard-host` blocks `up`, `down`,
  `restart`, `build`, and `devcontainer-*` lifecycle operations inside
  containers. The Dev Container keeps Docker access for `ps`, `ps-all`,
  `logs`, `config`, and `pull`, and sets `PLAYWRIGHT_HUB_WS_URL` for
  integration tests.
- `make` now defaults to `help`; `make rebuild` was removed (use
  `make build up`). Added `ps-all` and `pull`.

### Fixed

- Playwright Hub TTL pruning compares `now` against
  `last_seen + NODE_TTL` instead of subtracting timestamps, so the exact
  boundary stays stable despite floating-point rounding.

## [3.5.0]

### Added

- Resilient Hub node registration: nodes re-register with the Hub on a
  heartbeat (`PLAYWRIGHT_HUB_REGISTER_INTERVAL`, default `10`s) instead
  of registering once, so a node started while the Hub is down appears
  once the Hub is reachable, and a Hub restart needs no node restart.
  The first registration retries; periodic beats are single-attempt
  (the interval itself is the retry). Shutdown joins the heartbeat
  thread before `/unregister` so no registration lands after it.
- Hub node TTL (`PLAYWRIGHT_HUB_NODE_TTL`, default `30`s): entries not
  re-registered within the TTL are pruned from relay selection,
  `/nodes`, and `/health`, so a node that dies without `/unregister`
  stops receiving sessions. Keep the TTL at or above 3x the node
  interval; both values require a restart to apply.
- `GET /health` now also reports `{"nodes": <count>, "browsers":
  {<browser>: <count>}}` alongside `status`.

## [3.4.0]

### Added

- Common error base `PyscraperError`: `WebPageError`, `WebFileError`, and
  `HlsFileError` now share it, so `except PyscraperError` catches all three
  families. Existing names and inheritance are unchanged.
- Selenium click error subclasses: `WebPageClickInterceptedError`,
  `WebPageStaleElementReferenceError`, and `WebPageWebDriverError`.
- Unified browser errors: new `WebPageBrowserError` (generic Selenium /
  Playwright failures) and `WebPageConnectionError` (page fetch connection
  failures). `WebPageWebDriverError` remains as an alias of
  `WebPageBrowserError`; existing `except WebPageWebDriverError` keeps working.
- Empty HLS playlists now raise `HlsFileError` instead of succeeding with
  no segments (HTTP failures such as 404 still surface as the inner
  `WebFile*` error).
- `status_code` on errors: HTTP-origin failures (client/server errors)
  carry the HTTP status; non-HTTP failures leave it as `None`. No
  transient/permanent classification is performed.

### Changed

- Selenium click paths (`SeleniumWebPageElement.click()`,
  `WebPageSelenium.click()`, `open()`) now translate Selenium failures
  into `WebPage*` errors, so callers catch `WebPageError` alone instead
  of naming Selenium exceptions. Callers that caught bare Selenium
  exceptions from these paths need to catch `WebPageError` instead.
- Browser and fetch coverage extended to the public boundary: Selenium
  driver creation (`open()` now includes `_create_driver`), navigation /
  script operations, property reads (`html` / `cookies` / `user_agent` /
  `url`) and `dump`, Playwright `click` / `open` (Timeout is now
  distinguished from other `Error`s instead of a blanket
  `NoSuchElement`) plus the same property/`dump`/`switch_to_frame`
  coverage, `WebPageRequests` / `WebPageCurl` connection failures (Curl
  decode failures surface as `WebPageError`), `requests` / `urllib3`
  residue in `WebFile`, and playlist decode / ffmpeg merge failures in
  `HlsFile`. Invalid URLs and redirect loops are wrapped too, so
  `except ValueError` is no longer needed for fetch failures. Library
  code raises without `logger.error` prefix; logging stays with the
  caller. Failed `download()` calls keep their scratch files for
  inspection (see the retry notes in `docs/spec/downloads.md`).
- `WebPageRequests` still has no `raise_for_status`: non-2xx responses
  remain successful fetches. Deliberately not wrapped: programmer errors,
  local filesystem failures, and the `RemoteDisconnected` retry policy
  (see the Error model in `docs/spec/errors.md`).

## [3.3.0]

### Added

- Console views accept `?url=<percent-encoded-URL>` to prefill the URL
  field, including Selenium views without storage state. On initial load,
  an explicit URL takes precedence over the selected Playwright state's URL.

## [3.2.0]

### Added

- Explicit Selenium browser class names: `WebPageSeleniumChrome` and
  `WebPageSeleniumFirefox`. The original `WebPageChrome` and `WebPageFirefox`
  names remain available as aliases in both `pyscraper` and
  `pyscraper.webpage_selenium`; existing imports require no migration.

### Changed

- Dev Containers run as the non-root `vscode` user, with Python dependencies
  installed in the user's writable package directory. Rebuild existing
  containers to apply the configuration; see
  [setup](docs/development/setup.md).

## [3.1.0]

### Added

- Selenium per-node browser launch options: `SELENIUM_NODE_CHROME_OPTIONS`
  maps a node name to `{"args": [...], "excludeSwitches": [...]}` (injected
  as `goog:chromeOptions` for `selenium-chrome` sessions on that node only);
  `SELENIUM_NODE_FIREFOX_OPTIONS` maps a node name to
  `{"args": [...], "prefs": {...}}` (injected as `moz:firefoxOptions` for
  `selenium-firefox` sessions on that node only). When unset or blank the
  session request keeps its legacy shape. Invalid values fail fast at
  manager startup; profile selectors (`--user-data-dir`, `-profile`/`-P`/
  `--profile` forms) are rejected. See [console operations](docs/operations/console.md).

### Fixed

- Selenium session manager: Grid control traffic (session
  create/maximize/navigate/close) bypasses `HTTP(S)_PROXY` env; browser
  proxy stays a launch arg.
- `WebPageCurl` refetches after a `url` change instead of returning the
  stale cached result, and decodes with the instance encoding.
- `HlsFile.read(0)` returns `b""` without I/O instead of reading everything.
- `WebFile.seek` raises `WebFileSeekError` (instead of `TypeError`) when
  the file size is unknown; `WebFile.size` is now explicitly `int | None`.
- `HlsFile.read` raises `WebFileError` when skipping ahead past a segment
  whose size is unknown, instead of failing with `TypeError`.

### Changed

- Internal refactoring with no behavior change (all unit tests pass
  unmodified): shared URL query merging, profile/no-proxy helpers, HTML
  dump and scroll-position helpers, Selenium remote-options setup,
  Playwright browser subclasses, HLS resource enumeration, `WebFile`
  download steps, `try/finally` frame switching, lazy cached User-Agent,
  and dynamic `HlsFile.clear_cache`.
- Documented contracts only (no implementation change): `WebFile.exists` /
  `HlsFile.exists` reachability scope, and intentionally unhashable
  `WebPage` / `WebFile` equality.

## [3.0.0]

This is a breaking release; see **Migration** for the changes to apply.
The `temeteke/pyscraper-gateway` image is not updated past 2.x; use
`temeteke/pyscraper-console` instead.

### Breaking changes

#### Gateway renamed to console

- The `gateway/` directory, `Dockerfile.gateway`, the
  `temeteke/pyscraper-gateway` image, and every `GATEWAY_*` environment
  variable are renamed to their `console` equivalents.
- The UI data moved from `GET /api/endpoints` to the static
  `<base>/config.json` (`{"ui", "targets"}`, `Cache-Control: no-store`).
  The endpoint is removed.
- The UI title is `Console`; the tile overview no longer renders an
  `<h1>`.

#### Registry schema (`console/config.yaml`)

- The root key `endpoints:` is renamed to `targets:`; the file is now
  `console/config.yaml` (`CONSOLE_CONFIG_FILE`).
- `ui` (`columns`, `group_by`) and root `context_options` were added.
- `storage_state` is a mapping `{states: [...]}` only; the boolean form
  and the `enabled` key are rejected. Presence enables the state
  selector. The legacy `ids` list is still accepted (temporarily) and
  normalized to states.
- `label` and `novnc` are optional (`label` defaults to the id, `novnc`
  to `{host: id, port: 7900}`).
- `browser` is a closed enum
  (`playwright-chromium|playwright-firefox|playwright-webkit|selenium-chrome|selenium-firefox`)
  and must match `framework`.
- `node` is supported for both frameworks (Hub node name for Playwright,
  `pyscraper:node` for Selenium); `group` was added for
  `ui.group_by: group`.
- `context_options` is Playwright-only and validated against an
  allowlist; `storage_state` and `proxy` are rejected.

#### Session manager API

- The deprecated path-based state APIs were removed:
  `GET /api/playwright/state-files`,
  `POST /api/playwright/sessions/{id}/save`, and the path/dict form of
  the `storage_state` open field. States are loaded with `state_id` and
  saved with `PUT /api/playwright/states/{id}`.
- `POST /api/playwright/sessions` accepts `context_options` (allowlist,
  passed to `new_context`).

#### Development environment

- The `setup.cfg` extra is renamed from `gateway` to `console`
  (`pip install -e ".[console]"`).

### Added

- `ui.columns` (responsive `auto` or 1-12 fixed columns) and
  `ui.group_by` (`none`/`framework`/`group`) for the tile overview.
- `ui.tile_min_width` (tile minimum width in px, 160-1920) and
  `ui.tile_aspect` (`4:3`/`16:9`/`16:10`/`5:4`) so tile geometry is
  configurable instead of hardcoded.
- Configurable noVNC desktop size: `PLAYWRIGHT_SCREEN_WIDTH` /
  `PLAYWRIGHT_SCREEN_HEIGHT` for Playwright nodes (Xvfb, default
  `1280`/`720`) and upstream `SCREEN_WIDTH` / `SCREEN_HEIGHT` for
  Selenium nodes (`1280`/`720` in `compose.yaml`). Browser windows follow
  the desktop (Chromium/Firefox open with the native window size;
  WebKit sizes its window from the session viewport, so a viewport-less
  WebKit session shows the 720p default window).
  Sessions opened without a viewport use the native window size instead
  of Playwright's 720p default, so a headed browser fills the VNC
  desktop. Selenium sessions are maximized via the WebDriver maximize
  command before navigation.
- Root and per-target `context_options` (locale, timezone, viewport,
  user agent, color scheme, device scale factor, touch/mobile,
  extra HTTP headers), merged key by key (nested values are replaced as a
  whole) and applied to Playwright `new_context`.
- Storage-state metadata: `states[].label` and `states[].url`. The view
  prefills the URL from the selected state, supports `?state=<id>`
  deep links, loads noVNC iframes only when a tile becomes visible, and
  asks for confirmation when closing a Playwright session whose selected
  state was never saved.
- `CONSOLE_BASE_PATH` keeps working for any path prefix (e.g.
  `/console`); `/healthz` stays at the root regardless.

### Removed

- `GET /api/endpoints` and the generated `/run/gateway/endpoints.json`.
- The deprecated path-based Playwright state APIs (see above).
- The `storage_state` boolean/`enabled` registry forms.

### Fixed

- Playwright node (firefox): ignore the `-foreground` launch default so
  the numeric `-width` argument is not opened as `http://0.0.5.0/`.
- Playwright session manager: compute the Firefox/WebKit default
  viewports from `PLAYWRIGHT_SCREEN_WIDTH/HEIGHT` (same names as the
  nodes) so viewport-less sessions fill the desktop at any configured
  size (Firefox/WebKit outer windows land exactly on the desktop);
  keep the manager value in sync with the nodes.

### Migration

| v2.1.0 | v3.0.0 |
|--------|--------|
| `gateway/` directory | `console/` |
| `Dockerfile.gateway` | `Dockerfile.console` |
| `temeteke/pyscraper-gateway` | `temeteke/pyscraper-console` |
| `GATEWAY_*` env vars | `CONSOLE_*` (see console operations) |
| public path `/` (empty base) | `/` by default; `CONSOLE_BASE_PATH=/console` serves under `/console/` (`/` then `308`-redirects) |
| `GET /api/endpoints` -> `{endpoints: [...]}` | static `<base>/config.json` -> `{ui, targets: [...]}` |
| registry `endpoints:` | `targets:` |
| registry file `gateway/endpoints.yaml` | `console/config.yaml` |
| `storage_state: true\|false` / `{enabled, ids}` | `storage_state: {states: [...]}` (presence = enabled; `enabled`/boolean removed, `ids` accepted temporarily) |
| `novnc` required | optional (default `{host: id, port: 7900}`) |
| `label` required | optional (default `id`) |
| UI heading `PyScraper Gateway` | title `Console`, no `<h1>` |
| UI buttons Save / Close | Save / Close (Close now confirms unsaved state) |
| `GET /api/playwright/state-files`, `POST .../save` | `GET /api/playwright/states`, `PUT /api/playwright/states/{id}` |
| `pip install -e ".[gateway]"` | `pip install -e ".[console]"` |

## [2.1.0]

Backward-compatible release: storage states are addressed as id resources,
and the gateway UI selects among curated ids only.

### Added

#### State resources (Playwright session manager)

- `GET /api/playwright/states` -> `{"states": [{"id": ...}]}` lists the
  manageable `SESSION_STATE_DIR/*.json` ids (`.json` stems matching
  `^[a-z0-9-]+$`, at most 63 chars).
- `PUT /api/playwright/states/{id}` `{session_id}` creates/overwrites
  `SESSION_STATE_DIR/{id}.json` from that session;
  `DELETE /api/playwright/states/{id}` removes it. A malformed id is
  `422`, an unknown `session_id` is `404` (PUT), and a missing state is
  `404` (DELETE).
- `POST /api/playwright/sessions` accepts `state_id` to load a state
  (read as a JSON object up front, never re-opened); a state file whose
  top level is not an object is `422`; `state_id` together with
  `storage_state` is `422`. The OpenAPI schema documents the `state_id`
  pattern (`^[a-z0-9-]+$`) and 63-character limit.
- The id API manages regular files only: symlinks are rejected (`422`)
  and excluded from the listing, operations are pinned to a directory FD
  (`O_DIRECTORY | O_NOFOLLOW`) with `O_NOFOLLOW` reads and an
  `fstat`-based regular-file check, and writes are atomic (sibling temp
  file + `os.replace`) while preserving the existing file mode. State
  access cannot be redirected outside `SESSION_STATE_DIR`.

#### Registry

- `storage_state` accepts a mapping `{enabled?, ids?}` in addition to the
  v2.0.0 boolean; `/api/endpoints` always exposes the normalized
  `{enabled, ids}` shape. `ids` are the UI load/save candidates and must
  be unique across endpoints (`SESSION_STATE_DIR` is shared);
  `enabled: false` with a non-empty `ids` list is rejected at start.
- Omitting `storage_state` disables it, but an explicit
  `storage_state: null` is now a type error (previously accepted as
  disabled).

#### Gateway UI

- The Playwright view uses a single state selector (file names and the
  `.json` extension are never shown) plus a Save button: the selector
  lists the configured `storage_state.ids` (plus `(no state)`), Open
  loads the selected id when its file exists and opens fresh otherwise
  (Save can then create it), and Save writes the session to the selected
  id. With no configured ids Save is disabled. The selector is locked
  while a session is open, so the load source and save target stay the
  same id. The view starts fail-closed (Open disabled until the first
  session list succeeds), Open and Close are single-flight, stale list
  responses are ignored, an ambiguous Open result (network error, 5xx, or
  2xx without an id) stays fail-closed until a list succeeds, and an
  ambiguous endpoint state (more than one matching session) stays
  fail-closed rather than guessing.

### Deprecated

- Path-based state APIs are kept for compatibility but deprecated and
  planned for removal: `GET /api/playwright/state-files`, `POST
  /api/playwright/sessions/{id}/save` (`{path}`), and the path/dict form
  of the `storage_state` open field. Use the id resource (`states` /
  `state_id`) instead.
- The curated `storage_state.ids` restriction applies to the UI only.
  The API accepts any canonical id (`state_id`, `PUT
  /api/playwright/states/{id}`) for compatibility, but adding ids outside
  the registry is discouraged and planned for removal together with the
  path-based API.

## [2.0.0]

This is a breaking release; see **Migration** for the changes to apply.

### Breaking changes

#### Playwright v2 model

- Remote Playwright persistence moved from node-owned profiles (Chromium-only
  CDP) to client-owned `storage_state` (`storage_state=` /
  `save_storage_state()`, all browsers).
- The unimplemented `cookies_file` argument and the `node="chromium-profile"`
  Playwright service were removed (unrelated to the Selenium
  `chromium-profile` stereotype, which stays); use `node="chromium"` plus
  `storage_state` instead.
- `context_options` passes locale/timezone/viewport etc. through to context
  creation.
- `PLAYWRIGHT_*_URL` must be `ws://` (legacy CDP `http(s)://` is rejected).
- Playwright nodes are stateless `launch-server` workers: no CDP, no
  node-owned profiles.

#### Gateway is registry-driven

- The gateway renders its nginx config and the UI's endpoint list at container
  start from a single registry file (`gateway/endpoints.yaml`), replacing the
  fixed five-browser config.
- Registry entries are flat, one per exposed browser: `id`, `label`,
  `framework` (`playwright`/`selenium`), `browser`, optional `node`,
  `storage_state`, and `novnc: {host, port}`.
- Public URLs are role-based:
  - `<base>/` -- tile overview
  - `<base>/view/<id>` -- full-size view (was `<base>/view.html?browser=<target>`)
  - `<base>/vnc/<id>/` -- raw noVNC page (was `/<target>/vnc.html`)
  - `<base>/api/endpoints` -- endpoint list for the UI (was `/api/targets`)
- `GATEWAY_BASE_PATH` is supported (serve the gateway under a path prefix).
- The generated nginx config is `/etc/nginx/conf.d/gateway.conf` (the stock
  `default.conf` is removed); the UI data is `/run/gateway/endpoints.json`.
- Environment variables: added `GATEWAY_ENDPOINTS_FILE`, `GATEWAY_BASE_PATH`,
  `GATEWAY_PW_SESSION`, `GATEWAY_SE_SESSION`; removed `GATEWAY_PLAYWRIGHT_*`
  and `GATEWAY_SELENIUM_*` (noVNC hosts now come from the registry).

#### Session manager API

- The request field is `browser`; `target` is no longer accepted (renamed, no
  alias).
- List/open responses no longer include `target`.
- The Playwright state-file listing moved from `GET /api/state-files` to
  `GET /api/playwright/state-files`, and its response key from `files` to
  `state_files`.

### Added

- A configurable endpoint registry (`gateway/endpoints.yaml`) so browsers can
  be added, removed, or renamed without editing the image.
- `GATEWAY_BASE_PATH` to serve the gateway under a path prefix.
- Storage-state load/save controls in the per-browser view (Playwright entries
  with `storage_state: true`).

### Removed

- `gateway/nginx.conf` (replaced by the registry-driven generated config).
- `kubernetes/pyscraper.yml` (the gateway is configured via its registry;
  deployment manifests are environment-specific).

### Migration

| v1.x | v2.0.0 |
|------|--------|
| `gateway/nginx.conf` (mounted) | registry `gateway/endpoints.yaml` + generated config |
| `<base>/view.html?browser=<target>` | `<base>/view/<id>` |
| `/<target>/vnc.html` | `<base>/vnc/<id>/` |
| `GET /api/targets` | `GET /api/endpoints` |
| `GATEWAY_PLAYWRIGHT_*`, `GATEWAY_SELENIUM_*` | registry `novnc.host` per entry |
| `POST .../sessions {"target": ...}` | `POST .../sessions {"browser": ...}` |
| `GET /api/state-files` -> `{"files": [...]}` | `GET /api/playwright/state-files` -> `{"state_files": [...]}` |
| Playwright node-owned profiles / CDP | client-owned `storage_state` |
