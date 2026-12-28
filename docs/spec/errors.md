# Error specification

Implementation: `PyscraperError` in
[`pyscraper/errors.py`](../../pyscraper/errors.py), `WebPage*` in
[`pyscraper/webpage/errors.py`](../../pyscraper/webpage/errors.py), `WebFile*`
in [`pyscraper/webfile/errors.py`](../../pyscraper/webfile/errors.py), and
`HlsFileError` in [`pyscraper/hlsfile/`](../../pyscraper/hlsfile).

`pyscraper.errors.PyscraperError` is the common base class for the
`WebPage*` / `WebFile*` / `HlsFile*` families, so callers can catch failures
cross-cutting with a single `except PyscraperError`.
`WebPageBrowserError` is the unified generic browser automation failure.
The top-level `pyscraper` package exports `PyscraperError`, `WebPageError`,
`WebFileError`, and `HlsFileError`; detailed exception subclasses are imported
from `pyscraper.webpage` or `pyscraper.webfile`.

Built-in translation classifies transport failures into the typed exception
hierarchies below.

## Exception hierarchies

```text
PyscraperError
└─ WebPageError
   ├─ WebPageRequestError
   │  ├─ WebPageConnectionError
   │  │  ├─ WebPageSSLError
   │  │  └─ WebPageProxyError
   │  ├─ WebPageRequestTimeoutError
   │  │  ├─ WebPageConnectTimeoutError
   │  │  └─ WebPageReadTimeoutError
   │  └─ WebPageRedirectError
   ├─ WebPageResponseError
   │  ├─ WebPageClientError
   │  └─ WebPageServerError
   └─ browser automation errors
      ├─ WebPageTimeoutError
      ├─ WebPageNoSuchElementError
      ├─ WebPageClickInterceptedError
      ├─ WebPageStaleElementReferenceError
      └─ WebPageBrowserError

PyscraperError
└─ WebFileError
   ├─ WebFileRequestError
   │  ├─ WebFileConnectionError
   │  │  ├─ WebFileSSLError
   │  │  └─ WebFileProxyError
   │  ├─ WebFileRequestTimeoutError
   │  │  ├─ WebFileConnectTimeoutError
   │  │  └─ WebFileReadTimeoutError
   │  └─ WebFileRedirectError
   ├─ WebFileResponseError
   │  ├─ WebFileClientError
   │  └─ WebFileServerError
   └─ WebFileSeekError
```

`WebPageConnectionError` and `WebFileConnectionError` are the bases for SSL
and proxy failures. Request timeouts are siblings under `WebPageRequestError` /
`WebFileRequestError` (`WebPageRequestTimeoutError` /
`WebFileRequestTimeoutError` and their connect/read subclasses), not
connection errors. `WebPageTimeoutError` is reserved for browser interaction
timeouts and is not a transport timeout.
`WebPageResponseError` / `WebFileResponseError` carry `status_code` and `url`
(`url` is `None` when unavailable). Client errors cover 4xx and server errors
cover 5xx.

## Browser backends

Browser backends translate automation failures into `WebPage*` errors at the
public boundary (`open`, `click`, `wait`, navigation, scripts,
`save_storage_state`, property reads such as `html` / `cookies` / `user_agent` /
`url`, and `dump`):
`NoSuchElement` / `Timeout` where applicable, click interception and stale
references (Selenium), and anything else as `WebPageBrowserError`. Playwright
`TimeoutError` maps to `WebPageTimeoutError` by type, never by message.
Callers catch `WebPageError` without naming Selenium or Playwright exceptions.
The original cause is preserved via `__cause__` and the message is kept
(`raise X(e) from e`).

## HTTP page backends

Requests and curl_cffi translate [transport](transport.md#transport) failures
into the `WebPageRequestError` hierarchy (`WebPageConnectionError`,
`WebPageRequestTimeoutError`, and `WebPageRedirectError` are sibling branches).
Specific types are checked before their bases:

- both clients' connect timeout → `WebPageConnectTimeoutError`
- read timeout → `WebPageReadTimeoutError`; generic timeout → `WebPageRequestTimeoutError`
- `SSLError` / `CertificateVerifyError` → `WebPageSSLError`
- `ProxyError` → `WebPageProxyError`
- `TooManyRedirects` → `WebPageRedirectError`
- other `ConnectionError` / DNS errors → `WebPageConnectionError`
- other `RequestException` / `CurlError` → `WebPageRequestError`

Invalid URLs are wrapped as `WebPageRequestError` so no `except ValueError` is
needed for fetch failures. Curl decode failures surface as `WebPageError`.
Timeout causes remain available through `__cause__`.

By default non-2xx responses remain successful fetches
(`raise_for_status=False`). Passing `raise_for_status=True` to the HTTP page
constructor, or calling `WebPage.raise_for_status()` explicitly, raises
`WebPageClientError` for 4xx and `WebPageServerError` for 5xx with
`status_code` and `url`; 2xx/3xx do nothing. Calling the method before the
response is open raises `WebPageError`. The method does not close the
response. Automatic checking on a failed open closes the response and an owned
session before propagating (borrowed sessions remain open).

## WebFile

`WebFile` translates `requests` failures on open and `urllib3` failures while
reading with the same semantic granularity as HTTP pages: TLS, proxy, connect
read/timeout, redirect, other connection, and generic request failures map to
the matching `WebFile*` types. `urllib3` `NewConnectionError` /
`NameResolutionError` map to `WebFileConnectionError` before their
`ConnectTimeoutError` base, and `MaxRetryError` classifies its `reason` when
possible. `ResponseNotChunked` is checked before `ProtocolError` and maps to
`WebFileError` because it signals response-format misuse rather than a broken
connection. Other `urllib3` errors map to `WebFileError`; exceptions outside
`urllib3.exceptions.HTTPError` propagate unchanged. Original causes remain
available through `__cause__`.

`WebFile` status failures map to `WebFileClientError` /
`WebFileServerError` (`WebFileResponseError` carries `status_code` and `url`).
`WebFile.open()` checks status by default; passing `raise_for_status=False`
disables the automatic check. `WebFile.raise_for_status()` performs the same
2xx/3xx no-op, 4xx `WebFileClientError`, 5xx `WebFileServerError` inspection
manually and raises `WebFileError` when the response is not open; it does not
close the response. Automatic status checking calls
`response.raise_for_status()`: standard `requests.HTTPError` maps to the
status-code exception, while another exception raised by a custom Response
status implementation closes the response and propagates unchanged.
`exists()` is a simple reachability check independent of automatic status
checking: 2xx/3xx return `True` and 4xx/5xx return `False`. Use `open()` and
`raise_for_status()` when status-code details or exceptions are needed.
`WebFileSeekError` is raised for seek-range/offset failures as specified in
[Downloads](downloads.md#seeking). Calling `seek()` before the response is open
raises `WebFileError`.

Malformed response size headers raise `WebFileError`, while invalid or missing
size metadata yields the unknown-size behavior specified in
[Downloads](downloads.md). Implementation-level urllib3 classification details
live in [architecture](../development/architecture.md#error-translation-details).

## HlsFile

`HlsFileError` is available with the optional `hls` extra. `HlsFile` maps
playlist decode, playlist parse, and ffmpeg merge failures to
`HlsFileError`. An HTTP 200 response with an empty playlist also raises
`HlsFileError` (HTTP failures such as 404 still surface as the inner `WebFile*`
error). Segment download failures propagate as `WebFile*` errors carrying their
own `status_code`.

## Reachability checks

Reachability failures use these exception families; operation-specific
behavior is specified in [WebPage reachability checks](webpages.md#reachability-checks)
and [Downloads](downloads.md#recommended-pattern).

## Status codes

HTTP-origin failures carry `status_code` on the exception (client and server
errors). Non-HTTP failures (browser interaction, transport failures including
connection, timeout, TLS, proxy, and redirect errors, and HLS-level errors)
leave it as `None`.

## Deliberately not wrapped

Caller-side programmer errors (`ValueError` / `TypeError` /
`NotImplementedError` passed as arguments, argument guards, `_ensure_open`,
`Response is not opened`), local filesystem failures (`OSError` from `mkdir` /
`shutil.move` / `rmtree`), the `RemoteDisconnected` retry policy, and browser
session `close()` cleanup failures are not wrapped. Malformed response headers
are not caller errors and are wrapped as described above. No automatic
transient/permanent classification is performed; callers branch on the
exception type and `status_code` themselves.
