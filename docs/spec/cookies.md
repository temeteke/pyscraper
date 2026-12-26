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

Cookies are configured at construction time. Plain `{name: value}` mappings are
accepted at API boundaries and bound to the request URL (or an explicit domain)
as host-only cookies; non-empty mappings without a URL/domain are rejected, and
plain mappings are accepted only for HTTP(S) URLs. Empty mappings produce an
empty jar. A `CookieJar` preserves full scope and attributes.

Plain mappings are accepted only at construction time, not for
post-initialization mutation. Post-initialization setters, `cookie_jar`
accessors, live dict views, `request_cookies`, and `CookieDict` are intentionally
not part of the API.

## Reading cookies

`cookies` returns a detached canonical `CookieJar` copy, preserving attributes
and multiple scopes. The copy can be passed to a later acquisition. Use
`cookies.get_dict()` only for a lossy name/value convenience view.

## Transport ownership and response attributes

Cookie storage, expiry, insertion, deletion, and send policy stay with the
transport (requests, curl_cffi/libcurl, browsers). PyScraper harvests cookies
from their stores and preserves attributes such as `HttpOnly` / `SameSite` on
cookies already stored by the transport.

Response cookie helpers (`parse_response_cookies()`,
`mark_cookie_attributes()`, `sync_response_cookies()`) only preserve attributes
on cookies already stored by the transport. Cookie creation, expiry, deletion,
and domain/path policy remain with the transport.

Plain wrapper mappings cannot retain response attributes; custom wrappers pass
an explicit `CookieStore` to `sync_response_cookies()` (never installed
implicitly). `apply_cookie_jar(session, cookies, url=...)` is the public
storage-only helper.

Session factories, adoption, and scoped host-only policy are specified in
[Sessions](sessions.md). Console state restoration uses Playwright
`storage_state` rather than cookie mutation; see
[Console operations](../operations/console.md).
