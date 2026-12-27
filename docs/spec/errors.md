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

## Translator callbacks

`pyscraper.ExceptionTranslator` (also in `pyscraper.errors`) is
`Callable[[Exception, Exception | None], Exception | None]`. A translator
receives the original exception and the layer's built-in default translation
(which may be `None`).

- Returning an `Exception` raises that exception with the original preserved
  as `__cause__`.
- Returning `None` keeps the layer's default: the built-in translation when
  one exists, otherwise the original exception propagates.
- Exceptions raised by a translator propagate without re-entering that same
  translator; if the translated call occurs inside an outer page/file layer
  that also has a translator, the outer translator may receive it.

Session translators run during `session.request()` and receive `default=None`;
page/file translators run after exceptions escape the transport call. If both
layers are configured, the session translator runs first and the page/file
translator receives the resulting exception. See
[Sessions](sessions.md#exception-translators).

## Browser backends

Browser backends translate automation failures into `WebPage*` errors at the
public boundary (`open`, `click`, `wait`, navigation, scripts,
`save_storage_state`, property reads such as `html` / `cookies` / `user_agent` /
`url`, and `dump`):
`NoSuchElement` / `Timeout` where applicable, click interception and stale
references (Selenium), and anything else as `WebPageBrowserError`. Playwright
`TimeoutError` maps to `WebPageTimeoutError` by type, never by message.
`WebPageTimeoutError` is reserved for browser interaction timeouts (`wait()` /
`click()` and related operations), not HTTP request timeouts. Callers catch
`WebPageError` without naming Selenium or Playwright exceptions. The original
cause is preserved via `__cause__` and the message is kept (`raise X(e) from e`).

## HTTP page backends

HTTP backends translate connection failures, including request timeouts, into
`WebPageConnectionError` (`WebPageRequests`, `WebPageCurlCffi`, `WebPageCurl`)
without changing success semantics: the HTTP page backends still have no
`raise_for_status`, so non-2xx responses remain successful fetches. Invalid
URLs and redirect loops are wrapped too, so no `except ValueError` is needed
for fetch failures. `WebPageCurlCffi` maps curl_cffi connection/proxy/timeout
failures to `WebPageConnectionError` and other request failures to
`WebPageError`. Curl decode failures surface as `WebPageError`. Timeout causes
remain available through `__cause__`.

## WebFile

`WebFile` maps `requests` / `urllib3` failures to `WebFileConnectionError`
(connection, timeout, protocol, and proxy failures), `WebFileClientError` /
`WebFileServerError` (HTTP status errors with `status_code`), and
`WebFileError` for other request or read failures. Timeout causes remain
available through `__cause__`. Any exception raised by
`response.raise_for_status()` is passed to the configured translator. Standard
`requests.HTTPError` keeps the status-code default mapping and calls
`WebFile.close()` as before. A custom Response status exception has
`default=None` and `open_response()` cleans up only the response; going through
the normal `open()` path still runs the existing open-failure cleanup for an
owned session. The custom exception propagates unchanged unless the translator
returns a replacement. Returning the original exception re-raises it without
creating a self-referential `__cause__`.
`WebFileSeekError` is raised when range requests are unsupported, the total
size is unknown, the offset is negative or out of range, a positive-offset
reopen does not return HTTP 206 with a matching `Content-Range`, or the
response uses a non-identity `Content-Encoding`. Calling `seek()` before the
response is open raises `WebFileError`. `download()` rejects an initial 206
response with non-identity `Content-Encoding` as `WebFileError`.

`WebFile.size` uses the `Content-Range` complete-length when present, otherwise
`Content-Length`. Malformed non-integer or negative headers raise
`WebFileError` (with the original `ValueError` preserved as `__cause__` for
non-integers). Missing/blank headers, a 206 without `Content-Range`, and an
unknown complete-length (`*`) yield `None`; `download()` rejects an initial 206
response with unknown total size. Implementation-level urllib3 classification
details live in
[architecture](../development/architecture.md#error-translation-details).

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
checks the first response and maps 4xx to `False` (5xx raises
`WebFileServerError`); `HlsFile.exists()` checks only the first playlist
resource, maps 4xx, empty, or invalid playlists to `False`, and surfaces other
failures. See [Downloads](downloads.md#recommended-pattern).

## Status codes

HTTP-origin failures carry `status_code` on the exception (client and server
errors). Non-HTTP failures (browser interaction, connection errors including
timeouts, HLS-level errors) leave it as `None`.

## Deliberately not wrapped

Caller-side programmer errors (`ValueError` / `TypeError` /
`NotImplementedError` passed as arguments, argument guards, `_ensure_open`,
`Response is not opened`), local filesystem failures (`OSError` from `mkdir` /
`shutil.move` / `rmtree`), and the `RemoteDisconnected` retry policy are not
wrapped. Malformed response headers are not caller errors and are wrapped as
described above. No automatic transient/permanent classification is performed;
callers branch on the exception type and `status_code` themselves.
