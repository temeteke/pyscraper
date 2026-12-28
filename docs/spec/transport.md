# Transport specification

Transport definition, transport-neutral session state, session lifecycle, cookie
policy ownership, factories, adoption, and extension points shared by the HTTP
page backends and file handlers.

Implementation: the [`pyscraper/session/`](../../pyscraper/session) package.
See [Architecture](../development/architecture.md#module-responsibilities) for
the module inventory.

## Transport

In these specifications, "transport" means the underlying implementation that
performs HTTP requests or browser operations and owns connections, redirects,
the transport session's lifecycle, and cookie storage, sending, and expiry.

A transport session is the stateful client object inside a transport; it is
included in the transport layer. Examples:

- requests backend and `WebFile`: `requests.Session` and its cookie container
- curl_cffi backend: `curl_cffi.requests.Session` / libcurl
- browser backends: Selenium WebDriver or Playwright browser/context/session

pyscraper `WebPage` / `WebFile` / `HlsFile` objects and the canonical
`CookieJar` are wrappers or value models, not transports. Transport-owned
cookie metadata such as `HttpOnly` and `SameSite` stays with the transport.

## Transport-neutral session state

The pyscraper HTTP page/file session layer is transport-neutral. It manages
session configuration, ownership (owned vs borrowed), lifecycle policy,
request-header merging, default User-Agent handling, and a canonical
`CookieJar` snapshot. It is not a network transport itself: actual request
execution, redirects, connections, and live cookie storage are delegated to a
bound transport session (`requests.Session` or `curl_cffi.requests.Session`).

Browser backends (Selenium / Playwright) do not use this HTTP session layer;
they use the browser's own cookie and session APIs.

## Transport sessions

### Shared session lifecycle

Owned requests sessions apply `HostOnlyCookiePolicy` when preparing each
request. For curl_cffi, request/redirect/cookie matching is delegated to
curl_cffi/libcurl; pyscraper converts the canonical jar into curl_cffi's
container and refreshes its canonical cookie view. HTTP pages using curl_cffi
sessions avoid injecting the default User-Agent when `impersonate=` is active
so impersonation headers are not overridden.

Request headers are merged case-insensitively into the existing session header
container without replacing it. Keys differing only by case are removed before
the incoming value is applied, unrelated headers remain, and normal mapping
operations such as `update()` and item access remain available. Effective
header reads and default User-Agent detection follow the same rule. This
applies to owned and borrowed sessions; pyscraper does not prevent external
code from adding case-only duplicates later through direct container updates.
Implementation details live in
[Architecture](../development/architecture.md#shared-session-and-file-architecture).

`RequestsMixin` (`pyscraper.session.requests.RequestsMixin`) is a public
extension point for custom requests-backed page/file consumers. It subclasses
`HTTPSessionLifecycleMixin` to create owned `pyscraper.session.requests.Session`
objects and provides the shared lifecycle, request-header/User-Agent handling,
and canonical cookie state. `pyscraper.webpage.requests.WebPage`,
`WebFile`, and `HlsFile` use this mixin; callers extending those families can
subclass it without reimplementing
session lifecycle management.

### Borrowed sessions

Sessions supplied through `session=` without `adopt_cookie_policy()` remain
[borrowed transport](transport.md#transport): pyscraper reads and writes their
cookies without replacing
`prepare_request`, changing their cookie policy, or guaranteeing outbound
host-only enforcement. `close()` never closes a borrowed session and keeps it
available for later `open()` / `exists()` calls. Sessions owned by pyscraper
are closed and detached on `close()`.

Known borrowed sessions support session cookie access without policy changes.
See [Transport cookie access](#transport-cookie-access).

## Transport cookie access

Reading and atomically updating a transport's stored cookies belongs to the
session layer. Cookie meaning and conversion remain in `pyscraper.cookies`;
low-level container access, locking, and write-back helpers live in
`pyscraper.cookies.containers`, while session adapters live in
`pyscraper.session.cookies`.

Supported session types are explicit:

- pyscraper-owned `pyscraper.session.requests.Session` and
  `pyscraper.session.curl_cffi.Session`
- external `requests.Session` types and subclasses, including CloudScraper-like
  sessions with standard `RequestsCookieJar` storage
- external `curl_cffi.requests.Session` types and subclasses with curl_cffi
  `Cookies` storage

Browser sessions are excluded: Selenium and Playwright expose cookie RPCs
rather than a lockable local cookie jar and cannot provide the same atomic
read-transform-write contract. Arbitrary requests-like objects and replaced or
unknown cookie containers raise `UnsupportedCookieSessionError`.

pyscraper-owned sessions mix in `pyscraper.session.cookies.SessionCookieMixin`,
which provides
`read_cookie_jar(url=None, domain=None)` and
`transform_cookie_jar(transform, url=None, domain=None)`. `transform` receives
a detached canonical `CookieJar` and returns its replacement. The transport
cookie lock is held from snapshot creation through write-back; callback errors
leave the session unchanged, and write failures restore the previous cookies.
The existing `session.cookies` container (and curl_cffi's nested `.jar`) keeps
its identity and cookie attributes.

External sessions of the known types cannot have methods added implicitly.
Use `read_session_cookie_jar(session, ...)` and
`transform_session_cookie_jar(session, ...)` from `pyscraper` or
`pyscraper.session`; they resolve the same known-type adapters. A custom
session class can inherit `pyscraper.session.requests.Session`, inherit
`pyscraper.session.cookies.SessionCookieMixin` alongside a known transport
base, or remain a plain known
subclass and use the helpers without gaining methods. Session factories do not
wrap or subclass a supplied `session_class`; they instantiate that class
directly and apply the requested setup.

Direct construction of `pyscraper.session.requests.Session` and
`pyscraper.session.curl_cffi.Session` is the standard Python API when no setup
options are needed. Page and file cookie state uses the same known-session
adapters: unsupported session objects and unsupported cookie containers raise
`UnsupportedCookieSessionError`. This is narrower than the explicit
`apply_cookie_jar()` helper, which can also write to a plain writable mapping.

## Adoption and factories

Session factories provide optional setup helpers and extension points; direct
session construction remains available without them.

`adopt_cookie_policy(session)` explicitly adopts an external `requests.Session`,
preserving its class, cookie container identity, custom request preparation, and
ownership, and installs pyscraper's host-only requests cookie policy. It is
idempotent and returns the same session; first adoption rejects sessions
containing domainless cookies.

`create_requests_session()` defaults to `pyscraper.session.requests.Session`
and adds `response_class` / adapter factories and initial cookie/header setup.
`create_curl_cffi_session()` defaults to `pyscraper.session.curl_cffi.Session`
and instantiates custom `session_class` values directly. Both default classes
provide the session cookie methods; plain known subclasses passed by callers
work with the module-level cookie helpers.

`apply_cookie_jar()` is the explicit helper for replacing an existing session's
cookie store and returns a detached canonical snapshot. Transport-owned
`HttpOnly` / `SameSite` attributes are outside pyscraper's canonical model; see
[Cookies](cookies.md).

## Exceptions

Direct calls on pyscraper-owned or external sessions propagate transport
exceptions unchanged. HTTP `WebPage` backends, `WebFile`, and `HlsFile`
translate failures in their own layers into the typed exception hierarchies
described in [Errors](errors.md). `WebPage` / `WebFile` `exists()` checks
return Boolean reachability results (2xx/3xx `True`, 4xx/5xx `False`) and
bypass automatic status checking during their internal fetch.
