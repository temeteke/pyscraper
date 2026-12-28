# Cookie specification

PyScraper stores cookies canonically as `pyscraper.cookies.CookieJar` and
converts to and from requests, Selenium, Playwright, and curl_cffi formats at
the edges.

## Canonical model

Every canonical `Cookie` requires a domain scope; there is no "send everywhere"
cookie in the internal model. `CookieJar` preserves domain, path, host-only,
`Secure`, and expiry attributes. Cookies with the same name, domain, and path
replace each other regardless of host-only status.
`HttpOnly` and `SameSite` are not part of the canonical model; transport and
browser layers own those attributes.

[`pyscraper/cookies/model.py`](../../pyscraper/cookies/model.py) keeps the
canonical model free of backend imports. Raw HTTP cookie-container read/write
helpers live in
[`pyscraper/cookies/containers.py`](../../pyscraper/cookies/containers.py).
Session-oriented cookie application, including `apply_cookie_jar()` and
`UnsupportedCookieSessionError`, lives in
[`pyscraper/session/cookies.py`](../../pyscraper/session/cookies.py).
Requests-specific jar conversion and prepared-request host-only policy live in
[`pyscraper/cookies/requests_adapter.py`](../../pyscraper/cookies/requests_adapter.py).

## Construction inputs

Cookies are configured at construction time. Accepted inputs include a
`CookieJar`, a single `Cookie`, an iterable of `Cookie` objects, and a plain
`{name: value}` mapping. Plain mappings are bound to the request URL as
host-only cookies; non-empty mappings without an HTTP(S) URL are rejected.
Empty mappings produce an empty jar. A `CookieJar` preserves full scope and
supported attributes. Containers that expose a stdlib-compatible `.jar` (for
example curl_cffi `Cookies`) are converted from that jar, not as mappings, so
domain, path, `Secure`, and expiry attributes are preserved.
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

Public cookie imports: `Cookie`, `CookieJar`, and `coerce_cookie_jar` are
exported from `pyscraper.cookies` (`Cookie` and `CookieJar` also from
`pyscraper`). Session-oriented `apply_cookie_jar`,
`read_session_cookie_jar`, `transform_session_cookie_jar`, and
`UnsupportedCookieSessionError` are exported from `pyscraper`,
`pyscraper.session`, and `pyscraper.session.cookies`. Live transport-session
cookie access is specified in [Transport](transport.md#transport-cookie-access).
Conversion/typing helpers (`CookieInput`, `HostOnlyCookiePolicy`,
`HostOnlyRequestsCookieJar`, `coerce_cookie_jar`) are available from
`pyscraper.cookies`.

## Reading cookies

`cookies` returns a detached canonical `CookieJar` copy, preserving supported
attributes and multiple scopes. The copy can be passed to a later acquisition.
Use `cookies.get_dict()` only for a lossy name/value convenience view.

Live transport-session cookie access is specified in
[Transport cookie access](transport.md#transport-cookie-access).

## Browser conversion

`Cookie` rejects malformed, non-finite, or overflowing expiry values with
`ValueError`. `CookieJar.from_playwright()` / `from_selenium()` skip such
entries (and entries with invalid domains) instead of failing the whole
conversion. Finite negative Playwright expiries are treated as session cookies.
Browser `HttpOnly` / `SameSite` values are ignored on import and omitted on
export, so browser defaults apply after a canonical round trip.

## Transport ownership

The [transport](transport.md#transport) owns its cookie store, including
`HttpOnly` / `SameSite` parsing, storage, and enforcement. The canonical
`CookieJar` is a snapshot/conversion model covering name, value, domain, path,
host-only, secure, and expiry; it is not a full transport cookie
representation. Session policy ownership and adoption are specified in
[Transport](transport.md).
`apply_cookie_jar(session, cookies, url=...)` (in `pyscraper.session.cookies`)
returns a detached snapshot and raises `UnsupportedCookieSessionError` when the
session has no writable cookie container.

Console state restoration uses Playwright `storage_state` rather than cookie
mutation; see [Console operations](../operations/console.md).
