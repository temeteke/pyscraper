# Cookie specification

PyScraper stores cookies canonically as `pyscraper.cookies.CookieJar` and
converts to and from requests, Selenium, Playwright, and curl_cffi formats at
the edges.

## Canonical model

Every canonical `Cookie` requires a domain scope; there is no "send everywhere"
cookie in the internal model. `CookieJar` preserves domain, path, host-only,
`Secure`, `HttpOnly`, `SameSite`, and expiry attributes. Cookies with the same
name, domain, and path replace each other regardless of host-only status.

[`pyscraper/cookies/model.py`](../../pyscraper/cookies/model.py) keeps the
canonical model free of backend imports. Backend-independent `Set-Cookie`
metadata parsing and attribute marking live in
[`pyscraper/cookies/http_headers.py`](../../pyscraper/cookies/http_headers.py).
Requests-specific jar conversion and prepared-request host-only policy live in
[`pyscraper/cookies/requests_adapter.py`](../../pyscraper/cookies/requests_adapter.py).

## Construction inputs

Cookies are configured at construction time. Accepted inputs include a
`CookieJar`, a single `Cookie`, an iterable of `Cookie` objects, and a plain
`{name: value}` mapping. Plain mappings are bound to the request URL as
host-only cookies; non-empty mappings without an HTTP(S) URL are rejected.
Empty mappings produce an empty jar. A `CookieJar` preserves full scope and
attributes. Containers that expose a stdlib-compatible `.jar` (for example
curl_cffi `Cookies`) are converted from that jar, not as mappings, so domain,
path, `Secure`, `HttpOnly`, `SameSite`, and expiry attributes are preserved.
This container conversion is independent of session-type detection and handles
the optional dependency without making curl_cffi a required import. Domainless
entries still require `url` or `domain` under the same binding rules as stdlib
cookie jars. An explicit domain is accepted only by scope-aware helpers such as
`CookieJar.from_mapping(..., domain=...)` and `apply_cookie_jar(..., domain=...)`.

Page/file constructors do not accept cookie setters or live views:
`cookie_jar` accessors, `request_cookies`, and `CookieDict` are intentionally
not part of the API. `apply_cookie_jar(session, cookies, ...)` is the explicit
helper for replacing an existing session's cookie store, and accepts the same
mapping/jar inputs as constructors.

Public cookie imports: `Cookie`, `CookieJar`, `CookieStore`, `ResponseCookie`,
`apply_cookie_jar`, `UnsupportedCookieSessionError`, and response metadata
helpers are exported from both `pyscraper` and `pyscraper.cookies`. Live
transport-session cookie access is specified in [Sessions](sessions.md).
Conversion/typing helpers (`CookieInput`, `SameSite`, `HostOnlyCookiePolicy`,
`HostOnlyRequestsCookieJar`, `coerce_cookie_jar`) are available from
`pyscraper.cookies`.

## Reading cookies

`cookies` returns a detached canonical `CookieJar` copy, preserving attributes
and multiple scopes. The copy can be passed to a later acquisition. Use
`cookies.get_dict()` only for a lossy name/value convenience view.

For a live transport session, use the session-owned API described in
[Sessions](sessions.md). `pyscraper`-owned HTTP sessions provide
`read_cookie_jar()` and `transform_cookie_jar()`; known external
`requests.Session` and `curl_cffi.requests.Session` subclasses use
`read_session_cookie_jar()` and `transform_session_cookie_jar()`. Domainless
stored requests or curl_cffi cookies require `url` or `domain` with the same
validation as `coerce_cookie_jar()`. Browser sessions and unknown transports
are not part of this API.

## Browser conversion

`Cookie` rejects malformed, non-finite, or overflowing expiry values with
`ValueError`. `CookieJar.from_playwright()` / `from_selenium()` skip such
entries (and entries with invalid domains) instead of failing the whole
conversion. Finite negative Playwright expiries are treated as session cookies.

## Transport ownership and response attributes

The transport owns its cookie store. The canonical `CookieJar` is a
snapshot/conversion model: PyScraper selects applicable cookies (for example
`CookieJar.for_url()`), seeds the transport, harvests snapshots, and
synchronizes response metadata. Requests sessions owned or adopted by
pyscraper additionally apply the host-only request policy. Final storage,
expiry, deletion, and send authority remain with requests, curl_cffi/libcurl,
or the browser.

Response cookie helpers (`parse_response_cookies()`,
`mark_cookie_attributes()`, `sync_response_cookies()`) synchronize metadata
such as `HttpOnly` / `SameSite` for cookies already stored by the transport;
attributes absent from the latest response are cleared from matching cookies.
`parse_response_cookies()` validates domain/path metadata but does not store
cookies by itself.

Plain wrapper mappings cannot retain response attributes; custom wrappers pass
an explicit `CookieStore` to `sync_response_cookies()` (never installed
implicitly). `CookieStore` is a narrow response-metadata synchronization hook,
not the transport cookie adapter used for session reads and atomic updates.
`apply_cookie_jar(session, cookies, url=...)` returns a detached snapshot and
raises `UnsupportedCookieSessionError` when the session has no writable cookie
container.

Session factories, adoption, and scoped host-only policy are specified in
[Sessions](sessions.md). Console state restoration uses Playwright
`storage_state` rather than cookie mutation; see
[Console operations](../operations/console.md).
