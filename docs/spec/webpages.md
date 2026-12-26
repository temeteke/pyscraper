# WebPage specification

Public behavior of the `WebPage` family: backend selection, lifecycle,
parsing, routing metadata, and reachability checks.

Implementation: [`pyscraper/webpage/base.py`](../../pyscraper/webpage/base.py),
[`pyscraper/webpage/http.py`](../../pyscraper/webpage/http.py), and the backend
modules [`pyscraper/webpage/requests.py`](../../pyscraper/webpage/requests.py),
[`pyscraper/webpage/curl.py`](../../pyscraper/webpage/curl.py),
[`pyscraper/webpage/curl_cffi.py`](../../pyscraper/webpage/curl_cffi.py),
[`pyscraper/webpage/selenium.py`](../../pyscraper/webpage/selenium.py), and
[`pyscraper/webpage/playwright.py`](../../pyscraper/webpage/playwright.py).

## Optional browser backends

Selenium, Playwright, and curl_cffi are optional extras; importing a missing
backend raises an `ImportError` with the matching
`pip install "pyscraper[...]"` hint. Top-level `pyscraper` backend names are
loaded lazily so core HTTP/file use needs no browser dependencies. Direct
attribute access on a missing optional backend raises `ImportError`, so use
`importlib.util.find_spec()` for feature detection instead of `hasattr()`.

`curl_cffi.requests` is imported when the curl_cffi backend module loads, while
its top-level export remains lazy.

## Backend classes

`WebPage` is the abstract base class (HTML fetching/parsing contract,
XPath/CSS selectors). Each backend subclasses it:

- `WebPageRequests` (`WebPageHTTPMixin`, `RequestsMixin`, `WebPage`) - plain
  HTTP via `requests`
- `WebPageCurlCffi` (`WebPageHTTPMixin`, `HTTPSessionMixin`, `WebPage`) -
  optional curl_cffi backend (extra `curl-cffi`) with TLS impersonation
- `WebPageCurl` (`WebPage`) - `curl` subprocess for restricted environments
- `WebPageSelenium` (`WebPage`, abstract) - optional Selenium WebDriver backend
  (extra `selenium`) with `profile=` / `node=` / `capabilities=` support;
  `WebPageSeleniumFirefox` and `WebPageSeleniumChrome` are thin browser-specific
  subclasses
- `WebPagePlaywright` (`WebPage`, abstract) - optional Playwright backend
  (extra `playwright`) with `profile=` (local persistent contexts) / `node=`
  (Hub routing) / `storage_state=` / `context_options=` support;
  `WebPagePlaywrightChromium` / `WebPagePlaywrightFirefox` /
  `WebPagePlaywrightWebKit` are thin browser-specific subclasses. It also
  provides `RequestEntry` / `CaptureSession` for network capture and
  `save_storage_state()` for client-owned persistence.

## Lifecycle and state

All Selenium/Playwright browser classes are context managers, and state
validation goes through `_ensure_open()`. Opening and closing are explicit;
remote sessions are disposable and closing the client closes the node-side
browser.

Cookie construction and session ownership are specified in
[Cookies](cookies.md) and [Sessions](sessions.md).

## HTTP backends

HTTP page backends do not call `raise_for_status()`: non-2xx responses remain
successful fetches, and callers inspect status codes where available. Fetch
failures are translated as described in [Errors](errors.md).

`WebPageCurlCffi` converts the canonical `CookieJar` into curl_cffi's cookie
container, preserving host-only and domain flags. curl_cffi/libcurl handles
request and redirect cookie matching, redirect limits, redirect safety modes,
and credential handling; pyscraper only preserves response cookie attributes on
cookies already stored by curl_cffi/libcurl. Because libcurl treats loopback
(`localhost` / `127.0.0.1`) as a secure context, `Secure` cookies may be sent
over plain HTTP to loopback; non-loopback HTTP requests do not receive
`Secure` cookies.

Externally supplied sessions remain borrowed transport. `session=` and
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

`profile=` selects the browser profile directory (Firefox `-profile`, Chrome
`--user-data-dir`) and takes precedence over the legacy
`SELENIUM_FIREFOX_PROFILE` / `SELENIUM_CHROME_PROFILE` environment variables.
For Chrome Grid sessions, `profile=` / `SELENIUM_CHROME_PROFILE` adds a
client-side `--user-data-dir`; with `node=` this may override the node-owned
profile. Omit them for profile nodes. Operational examples and Compose node
routing are documented in [Selenium Grid operations](../operations/selenium.md).

## Playwright persistence and remote browsers

Playwright persistence is client-owned via `storage_state` (cookies and
localStorage); Selenium keeps node-owned profiles. The ownership models are
deliberately separated and never mixed.

- Local `profile=` launches with `launch_persistent_context`; cookies and
  storage survive across sessions.
- `storage_state=` works locally and remotely for all three browsers.
  `save_storage_state()` returns the state dict or writes it to a path; the
  internal Playwright context is never exposed. `storage_state` is ignored with
  a warning for local persistent contexts (`profile=`).
- `context_options` passes generic options (locale, timezone, viewport, etc.)
  to context creation. If both `context_options["proxy"]` and proxy environment
  variables (`HTTPS_PROXY`/`HTTP_PROXY`) are set, the environment wins.
- Remote connections accept only `ws://` or `wss://` Hub URLs; `http(s)://`
  URLs (legacy CDP) are rejected. `node=` selects a node by name (taken as-is
  even if its browser differs); when omitted the Hub selects a node whose
  `browser` matches the client. The Hub is fail-closed: missing/invalid launch
  headers, an unknown node, or no node for the requested browser is rejected
  instead of falling back to another browser. `profile` is ignored with a
  warning for remote connections; use `storage_state=` for persistence.
- Remote browsers are always headed under Xvfb, even when the client passes
  `headless`; the flag reaches the Hub only as routing metadata.
- Remote sessions are disposable: closing the client closes the node-side
  browser. Persist with `save_storage_state()` before closing.

Hub ports, environment variables, display sizing, and console integration are
documented in [Playwright Hub operations](../operations/playwright.md).

## Reachability checks

`WebPageRequests.exists()` and `WebPageCurlCffi.exists()` are page-family
reachability checks. They use a GET when the page is not open (and close it
again), leave an already-open response intact, return `True` for 2xx/3xx and
`False` for 4xx, raise `WebPageError` with `status_code` for 5xx, and let
connection/timeout failures propagate. They are reachability checks, not
validity checks.

`WebPageSelenium*`, `WebPagePlaywright*`, and `WebPageCurl` do not expose an
HTTP status, so they intentionally have no `exists()`; inspect the expected
content instead. `WebFile.exists()` / `HlsFile.exists()` keep their own
contract (first resource only, 4xx maps to `False`); see
[Downloads](downloads.md) and [Errors](errors.md).
