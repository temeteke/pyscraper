# Error specification

Implementation: `PyscraperError` in
[`pyscraper/errors.py`](../../pyscraper/errors.py), `WebPage*` in
[`pyscraper/webpage/base.py`](../../pyscraper/webpage/base.py), `WebFile*` in
[`pyscraper/webfile.py`](../../pyscraper/webfile.py), and `HlsFileError` in
[`pyscraper/hlsfile.py`](../../pyscraper/hlsfile.py).

`pyscraper.errors.PyscraperError` is the common base class for the
`WebPage*` / `WebFile*` / `HlsFile*` families, so callers can catch failures
cross-cutting with a single `except PyscraperError`.
`WebPageBrowserError` is the unified generic browser automation failure.

## Browser backends

Browser backends translate automation failures into `WebPage*` errors at the
public boundary (`open`, `click`, `wait`, navigation, scripts, property reads
such as `html` / `cookies` / `user_agent` / `url`, and `dump`):
`NoSuchElement` / `Timeout` where applicable, click interception and stale
references (Selenium), and anything else as `WebPageBrowserError`. Playwright
`TimeoutError` maps to `WebPageTimeoutError` by type, never by message. Callers
catch `WebPageError` without naming Selenium or Playwright exceptions. The
original cause is preserved via `__cause__` and the message is kept
(`raise X(e) from e`).

## HTTP page backends

HTTP backends translate connection failures into `WebPageConnectionError`
(`WebPageRequests`, `WebPageCurlCffi`, `WebPageCurl`) without changing success
semantics: the HTTP page backends still have no `raise_for_status`, so non-2xx
responses remain successful fetches. Invalid URLs and redirect loops are
wrapped too, so no `except ValueError` is needed for fetch failures.
`WebPageCurlCffi` maps curl_cffi connection/proxy failures to
`WebPageConnectionError`, timeouts to `WebPageTimeoutError`, and other request
failures to `WebPageError`. Curl decode failures surface as `WebPageError`.

## WebFile

`WebFile` maps `requests` / `urllib3` residue to `WebFile*` errors the same way.
It declares `urllib3>=2.8.0,<3` directly: 2.8.0 is the first release with every
published advisory fixed, 1.26 is EOL, and the tests cover the 2.x-only
`NameResolutionError`; the `<3` cap matches requests' own constraint.

`open_response()` keeps the request-side mapping (connection →
`WebFileConnectionError`, timeout → `WebFileTimeoutError`, other
`RequestException` → `WebFileError`). `read()` narrows its `urllib3` mapping by
category:

- `NewConnectionError` (which covers `NameResolutionError`), `ProtocolError`,
  `MaxRetryError`, `SSLError`, `ProxyError`, `IncompleteRead`, and
  `InvalidChunkLength` become `WebFileConnectionError`.
- The `TimeoutError` family becomes `WebFileTimeoutError`.
- Everything else (`ResponseNotChunked`, `DecodeError`, other `HTTPError` such
  as `PoolError` or `LocationValueError`) becomes the base `WebFileError`.

The `NewConnectionError` case is matched before `TimeoutError` because it is
itself a `TimeoutError` (via `ConnectTimeoutError`), and `ResponseNotChunked`
is matched before `ProtocolError` because it subclasses it.
`ResponseNotChunked` is response-format misuse (also a `ValueError`), so it is
deliberately not classified as a connection failure. Exceptions outside the
`urllib3.exceptions.HTTPError` hierarchy propagate unchanged.

`WebFile.size` uses the `Content-Range` complete-length when present, otherwise
`Content-Length`. It wraps a malformed non-integer or negative header in
`WebFileError`, with the original `ValueError` preserved as `__cause__` for
non-integers. Response headers are server-origin, so this is not covered by the
programmer-error rule below. A missing or blank `Content-Length`, a blank
`Content-Range`, a 206 response without `Content-Range` (its `Content-Length`
is only the partial body length), and a complete-length of `*` (unknown, per
RFC 9110) yield `None`. `download()` rejects an initial 206 response whose total
size is unknown rather than saving a partial body as the complete file.

## HlsFile

`HlsFileError` is available with the optional `hls` extra. `HlsFile` maps
playlist decode, playlist parse, and ffmpeg merge failures to
`HlsFileError`. An HTTP 200 response with an empty playlist also raises
`HlsFileError` (HTTP failures such as 404 still surface as the inner `WebFile*`
error). Segment download failures propagate as `WebFile*` errors carrying their
own `status_code`.

## Reachability checks

`WebPageRequests.exists()` and `WebPageCurlCffi.exists()` are status-code
reachability checks; see
[WebPage reachability checks](webpages.md#reachability-checks) for the full
contract. They are reachability checks, not validity checks. `WebFile.exists()`
/ `HlsFile.exists()` keep their own contract (first resource only, 4xx maps to
`False`; other failures surface).

## Status codes

HTTP-origin failures carry `status_code` on the exception (client and server
errors). Non-HTTP failures (browser interaction, connection errors, timeouts,
HLS-level errors) leave it as `None`.

## Deliberately not wrapped

Caller-side programmer errors (`ValueError` / `TypeError` /
`NotImplementedError` passed as arguments, argument guards, `_ensure_open`,
`Response is not opened`), local filesystem failures (`OSError` from `mkdir` /
`shutil.move` / `rmtree`), and the `RemoteDisconnected` retry policy are not
wrapped. Malformed response headers are not caller errors and are wrapped as
described above. No automatic transient/permanent classification is performed;
callers branch on the exception type and `status_code` themselves.
