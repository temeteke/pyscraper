# WebPage specification

Public behavior of the `WebPage` family: backend selection, lifecycle,
parsing, routing metadata, and reachability checks.

Implementation: the [`pyscraper/webpage/`](../../pyscraper/webpage) package.
See [Architecture](../development/architecture.md#module-responsibilities) for
the module inventory.

## Optional browser backends

Selenium, Playwright, and curl_cffi are optional extras; importing a missing
backend raises an `ImportError` with the matching
`pip install "pyscraper[...]"` hint. Top-level `pyscraper` backend names are
loaded lazily so core HTTP/file use needs no browser dependencies. Direct
attribute access on a missing optional backend raises `ImportError`, so use
`importlib.util.find_spec()` for feature detection instead of `hasattr()`.

`curl_cffi.requests` is imported when the curl_cffi backend module loads, while
its top-level export remains lazy. Importing either browser package loads its
base and all variant submodules; top-level browser exports remain lazy so core
imports do not load those packages.

## Backend classes

`WebPage` (in `pyscraper.webpage`) is the abstract base class (HTML
fetching/parsing contract, XPath selectors). Each backend subclasses it:

- `pyscraper.webpage.requests.WebPage` (`WebPageHTTPMixin`, `RequestsMixin`,
  base `WebPage`) - plain HTTP via `requests`
- `pyscraper.webpage.curl_cffi.WebPage` (`WebPageHTTPMixin`,
  `HTTPSessionLifecycleMixin`, base `WebPage`) - optional curl_cffi backend
  (extra `curl-cffi`) with TLS impersonation
- `pyscraper.webpage.curl.WebPage` (base `WebPage`) - `curl` subprocess for
  restricted environments
- `SeleniumWebPage` (`WebPage`, abstract; `pyscraper.webpage.selenium.base`) -
  optional Selenium WebDriver backend (extra `selenium`) with `profile=` /
  `node=` / `capabilities=` support. Each browser variant lives in its own
  submodule and exposes its canonical class as `WebPage`:
  `pyscraper.webpage.selenium.firefox.WebPage` and
  `pyscraper.webpage.selenium.chrome.WebPage`.
- `PlaywrightWebPage` (`WebPage`, abstract;
  `pyscraper.webpage.playwright.base`) - optional Playwright backend (extra
  `playwright`) with `profile=` (local persistent contexts) / `node=` (Hub
  routing) / `storage_state=` / `context_options=` support. Each browser
  variant lives in its own submodule and exposes its canonical class as
  `WebPage`: `pyscraper.webpage.playwright.chromium.WebPage`,
  `pyscraper.webpage.playwright.firefox.WebPage`, and
  `pyscraper.webpage.playwright.webkit.WebPage`.
  `pyscraper.webpage.playwright.base` provides `RequestEntry` /
  `CaptureSession` for network capture, and `PlaywrightWebPage` provides
  `save_storage_state()` for client-owned persistence. Top-level
  `pyscraper.CaptureSession` and `pyscraper.RequestEntry` remain deprecated
  compatibility aliases to these classes.

Legacy class names remain supported compatibility aliases to the same canonical
classes: `WebPageRequests`, `WebPageCurlCffi`, and `WebPageCurl` are also
available as top-level `pyscraper` exports. For browser backends, package-level
base aliases `WebPageSelenium` / `WebPagePlaywright` and variant aliases
(`WebPageSeleniumFirefox`, `WebPagePlaywrightChromium`, etc.) remain on their
browser packages; the variant aliases also remain top-level `pyscraper`
exports. Canonical module imports remain the preferred API.

## Lifecycle and state

All page classes are context managers. `open()` and `close()` are explicit;
remote sessions are disposable and closing the client closes the node-side
browser.

- `url` can be changed only while the page is closed; assigning it while
  open raises `WebPageError`. Reopen explicitly after changing it.
  The curl subprocess backend (`pyscraper.webpage.curl.WebPage`) is the
  exception: it has no open state (`open()` / `close()` are no-ops), fetches
  `html` lazily on first access, caches it, and invalidates the cache when
  `url` is assigned.
- `encoding` may be changed while open without refetching. HTTP backends
  resolve decoding from explicit `encoding`, BOM, the `Content-Type` charset,
  the document's XML declaration or meta charset, apparent/backend encoding,
  and finally UTF-8; encoding names are normalized to valid text codecs,
  unusable codecs are ignored, and `html` and parsed HTML use the same
  resolved encoding. HTML serialization falls back to UTF-8 when the selected
  codec is not supported by lxml. Browser
  backends apply it to `get_html()` / `get_innerhtml()` serialization, while
  element `html` / `inner_html` return the browser-reported markup unchanged
  and DOM retrieval itself is unchanged. For the curl subprocess backend, set
  `encoding` before the first `html` access.
- `dump()` returns a `list[Path]`: HTTP/Curl return `[html_path]`, while
  Selenium/Playwright return the HTML path followed by screenshot paths.
- The HTTP page backends, `WebFile`, and `HlsFile` expose
  `headers` as a detached copy. Before a borrowed session is opened, configured
  `request_headers` are merged over its headers; assigning a mapping replaces
  the configured headers and updates an active session. Mutating the returned
  dict does not change the object, and an active session's `User-Agent` is
  preserved.

Shared parsing methods are `get(xpath)`, `xpath(xpath)`, `get_html()`,
`get_innerhtml()`, `get_with_retry()`, and `dump()`. `WebPageElement` exposes
`html`, `inner_html`, `text`, `inner_text`, `attributes`, `get()`, `xpath()`,
and `itertext()` where supported by the backend. Element `wait()` and
`scroll(block, inline)`
operate within the element's scope. `wait(xpath, timeout=10)` waits for the
element to be attached to the DOM (presence, not visibility), matching both
Selenium and Playwright. `get(xpath, timeout=0)` only waits when a positive
`timeout` is given. `click(xpath, timeout=10)` waits for the element to become
clickable/actionable; element `click(timeout=0)` performs no additional
clickability wait unless a positive timeout is given. Timeouts are in seconds.
For `wait()` and `click()`, Playwright's `timeout=0` omits an explicit timeout
and therefore uses Playwright's default timeout instead of disabling waiting;
Selenium performs an immediate presence check for `wait(timeout=0)`, an
immediate clickability/actionability check for page `click(timeout=0)`, and
element `click(timeout=0)` attempts the click without an additional wait.
`with element.switch():` and
`with page.switch_to_frame(xpath):` temporarily scope subsequent DOM queries and
interactions to the referenced frame and restore the previous scope on exit.
Navigation/history/reload, viewport/screenshot capture, and network capture
remain bound to the root page; HTML retrieval and scrolling follow the active
frame. Navigating the root page while inside a frame scope may detach the
active frame, so exit the frame scope before navigating.

Cookie construction and session ownership are specified in
[Cookies](cookies.md) and [Sessions](sessions.md).

## HTTP backends

HTTP page backends (requests and curl_cffi) accept
`raise_for_status: bool = False` (stored privately and never overriding the
public `raise_for_status()` method); the curl subprocess backend has no
response status and does not expose this option. By default the HTTP backends
do not raise on non-2xx responses: callers inspect status codes or call
`raise_for_status()`, which raises `WebPageClientError` for 4xx and
`WebPageServerError` for 5xx (carrying `status_code` and `url`), does nothing
for 2xx/3xx, raises `WebPageError` if the response is not open, and does not
close the response. With `raise_for_status=True`, the check runs after a
response is opened; a failure closes the response and any owned session before
propagating, leaving borrowed sessions open. Fetch failures are translated as
described in [Errors](errors.md).

The curl_cffi backend converts the canonical `CookieJar` into curl_cffi's
cookie container, preserving host-only and domain flags. curl_cffi/libcurl handles
request and redirect cookie matching, redirect limits, redirect safety modes,
and credential handling; pyscraper only preserves response cookie attributes on
cookies already stored by curl_cffi/libcurl. Because libcurl treats loopback
(`localhost` / `127.0.0.1`) as a secure context, `Secure` cookies may be sent
over plain HTTP to loopback; non-loopback HTTP requests do not receive
`Secure` cookies.

Externally supplied sessions remain borrowed transport: they are not closed
when the page closes and remain reusable for later opens. `session=` and
`impersonate=` are mutually exclusive.

## Selenium routing and capabilities

When `SELENIUM_FIREFOX_URL` / `SELENIUM_CHROME_URL` is set, the Selenium
backends connect to a Grid. `node=` is forwarded as the `pyscraper:node` Grid
capability so the distributor routes the session to the matching node
stereotype; `node` and `capabilities` are merged, with `node` winning on a
duplicate key. Capability keys overlapping dedicated arguments or environment
settings (`page_load_strategy`, `language`, `profile`) are overridden by those
settings. Reserved option keys such as `moz:firefoxOptions` and
`goog:chromeOptions` must not be passed. `proxy` cannot be set through
`capabilities`; configure it with `HTTP_PROXY`, `HTTPS_PROXY`, and `NO_PROXY`.
Unsupported or non-JSON-serializable entries are excluded from the session
request and logged as warnings. `capabilities` and `node` are ignored during
local (non-Grid) execution.

`profile=` selects the browser profile directory. Local Firefox uses a
`FirefoxProfile`; local Chrome and Grid Chrome use `--user-data-dir`; Grid
Firefox uses `-profile`. Profile environment variables are not read. For
Chrome Grid sessions, `profile=` adds a client-side `--user-data-dir`; with
`node=` this may override the node-owned profile, so omit it for profile nodes.
`HTTP_PROXY`, `HTTPS_PROXY`, and `NO_PROXY` are applied uniformly to local and
Grid sessions for both browsers. Firefox and Chrome share the same constructor
parameter set and order. Operational examples and Compose node routing are
documented in [Selenium Grid operations](../operations/selenium.md).

## Playwright persistence and remote browsers

Remote Playwright persistence is client-owned via `storage_state` (cookies
and localStorage); local `profile=` uses a browser-side persistent context via
`launch_persistent_context`. Selenium keeps node-owned profiles. The ownership
models are deliberately separated and never mixed.

- Local `profile=` launches with `launch_persistent_context`; cookies and
  storage survive across sessions.
- `storage_state=` works locally and remotely for all three browsers.
  `save_storage_state(path=None)` always returns the state dict; when `path`
  is given, the same state is also written to that file. The internal
  Playwright context is never exposed. `profile=` and `storage_state=` are
  mutually exclusive and raise `ValueError` when combined.
- `context_options` passes generic options (locale, timezone, viewport, etc.)
  to both persistent and regular contexts. If both `context_options["proxy"]`
  and proxy environment variables (`HTTPS_PROXY`/`HTTP_PROXY`) are set, the
  environment wins.
- Remote connections accept only `ws://` or `wss://` Hub URLs; `http(s)://`
  URLs (legacy CDP) are rejected. `node=` selects a node by name (taken as-is
  even if its browser differs); when omitted the Hub selects a node whose
  `browser` matches the client. The Hub is fail-closed: missing/invalid launch
  headers, an unknown node, or no node for the requested browser is rejected
  instead of falling back to another browser. `profile` is rejected for remote
  connections and raises `ValueError`; use `storage_state=` for persistence.
- Remote browsers are always headed under Xvfb, even when the client passes
  `headless`; the flag reaches the Hub only as routing metadata.
- `capture()` requires an open page and raises `WebPageError` immediately;
  `CaptureSession` validates the open state when entered/used and raises
  `WebPageError` before `open()`.
- Remote sessions are disposable: closing the client closes the node-side
  browser. Persist with `save_storage_state()` before closing.

Hub ports, environment variables, display sizing, and console integration are
documented in [Playwright Hub operations](../operations/playwright.md).

## Reachability checks

The requests and curl_cffi page backends expose page-family reachability
checks via `exists()`. They use a GET when the page is not open (and close it
again), leave an already-open response intact, return `True` for 2xx/3xx and
`False` for 4xx/5xx, and let transport failures (connection, timeout, SSL,
proxy, redirect) propagate. The internal reachability fetch bypasses automatic
status checking and status translator mapping, so `raise_for_status=True` on
the page constructor does not change `exists()` results. Use `open()` followed
by `raise_for_status()` or inspect `response.status_code` for status details.
They are reachability checks, not validity checks.

Selenium and Playwright page backends, and the curl subprocess backend, do not
expose an HTTP status, so they intentionally have no `exists()`; inspect the expected
content instead. `WebFile.exists()` / `HlsFile.exists()` use the same simple
reachability check (first resource only, 2xx/3xx `True`, 4xx/5xx `False`);
see [Downloads](downloads.md) and [Errors](errors.md).
