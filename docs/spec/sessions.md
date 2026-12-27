# Session specification

Session lifecycle, cookie policy ownership, factories, adoption, and extension
points shared by the HTTP page backends and file handlers.

Implementation: the [`pyscraper/session/`](../../pyscraper/session) package.
See [Architecture](../development/architecture.md#module-responsibilities) for
the module inventory. The legacy `pyscraper.requests`, `pyscraper.sessions`, and
`pyscraper.http_session` module paths are deprecated compatibility shims.

## Shared session lifecycle

Owned requests sessions apply `HostOnlyCookiePolicy` when preparing each
request. For curl_cffi, request/redirect/cookie matching is delegated to
curl_cffi/libcurl; pyscraper converts the canonical jar into curl_cffi's
container and synchronizes response metadata. HTTP pages using curl_cffi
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
and canonical cookie state. `WebPageRequests`, `WebFile`, and `HlsFile` use this
mixin; callers extending those families can subclass it without reimplementing
session lifecycle management.

## Borrowed sessions

Sessions supplied through `session=` without `adopt_cookie_policy()` remain
borrowed transport: pyscraper reads and writes their cookies without replacing
`prepare_request`, changing their cookie policy, or guaranteeing outbound
host-only enforcement. `close()` never closes a borrowed session and keeps it
available for later `open()` / `exists()` calls. Sessions owned by pyscraper
are closed and detached on `close()`.

Known borrowed sessions support session cookie access without policy changes.
See [Session cookie access](#session-cookie-access).

## Session cookie access

Reading and atomically updating a transport's stored cookies belongs to the
session layer. Cookie meaning and conversion remain in `pyscraper.cookies`;
transport container access, locking, and write-back live in session adapters.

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
options are needed. The old `PyscraperRequestsSession` and
`PyscraperCurlCffiSession` names remain deprecated aliases that return the
same canonical classes. Accessing them from canonical namespaces emits
`DeprecationWarning`; importing a legacy shim module emits the module warning,
and legacy class attributes on those shims add no second warning. These
deprecated names and shims will be removed in a future major release.

`CookieStore` remains the separate explicit hook for custom wrappers that only
need response-cookie attribute synchronization via
`sync_response_cookies(..., store=...)`; it is not discovered or used as a
session cookie adapter. See [Cookies](cookies.md).

## Adoption and factories

Session factories provide optional setup helpers and extension points; direct
session construction remains available without them.

`adopt_cookie_policy(session)` explicitly adopts an external `requests.Session`,
preserving its class, cookie container identity, custom request preparation, and
ownership, and installs pyscraper's host-only requests cookie policy plus
response-attribute marking. It is idempotent and returns the same session;
first adoption rejects sessions containing domainless cookies.

`create_requests_session()` defaults to `pyscraper.session.requests.Session`
and adds `response_class` / adapter factories and initial cookie/header setup.
`create_curl_cffi_session()` defaults to `pyscraper.session.curl_cffi.Session`
and instantiates custom `session_class` values directly. Both default classes
provide the session cookie methods; plain known subclasses passed by callers
work with the module-level cookie helpers.

`mark_cookie_attributes()` and `sync_response_cookies()` synchronize
attributes on cookies already stored by the transport (including clearing
attributes absent from the latest response); see [Cookies](cookies.md).

## Exception translators

`ExceptionTranslator` callback semantics are defined in
[Errors](errors.md#translator-callbacks). HTTP `WebPage` backends (requests /
curl_cffi), `WebFile`, and `HlsFile` accept an explicit
`exception_translator=` constructor argument. It covers transport translation,
automatic HTTP status checks on open, `WebFile` read translation, and HLS
resource requests (not Selenium/Playwright). Explicit `raise_for_status()`
method calls raise their response errors directly without invoking the
translator, and `exists()` performs its Boolean status classification
(2xx/3xx `True`, 4xx/5xx `False`) without translator mapping.

`ExceptionTranslatedSession(session, exception_translator=None)` is the
translation boundary for direct session calls, for both pyscraper-owned and
external sessions. It keeps the supplied session unchanged in its read-only
`session` property and exposes its own translator through the read-only
`exception_translator` property (`None` when omitted). The view translates
exceptions raised by calls to `request()` and the standard HTTP methods (`get`,
`post`, `put`, `patch`, `delete`, `head`, `options`); each forwards arguments
to the same named method on the underlying session. With no translator, calls
pass through unchanged.

The view does not proxy state or lifecycle: use the read-only `session`
property for headers, cookies, custom methods, `close()`, and other transport
APIs. An `ExceptionTranslatedSession` is not a `requests.Session` or
`curl_cffi.requests.Session` instance and is not accepted by session cookie
helpers. Because it does not expose session state, it must not be passed as
the `session=` argument to `WebPage`, `WebFile`, or `HlsFile`; pass the
underlying session instead. Calls made directly on the underlying session
bypass translation.

`compose_exception_translators(*translators)` returns a single translator
that tries callbacks in order. Every callback receives the same original
exception and default; the first callback returning an exception wins, and
returning `None` defers to the next callback. `None` arguments are ignored.
The resulting callback follows the same return and cause-chaining rules as
other translators.

The `exception_translator=` arguments on `create_requests_session()`,
`create_curl_cffi_session()`, and the owned
`pyscraper.session.requests.Session` /
`pyscraper.session.curl_cffi.Session` constructors are deprecated
compatibility APIs and emit `DeprecationWarning` when a non-`None` translator
is supplied. They configure translation in place as before. Passing `None`
does not emit the deprecation warning. `adopt_exception_translator()` is
likewise a deprecated compatibility API and emits `DeprecationWarning`. It
wraps and preserves the session's current `request` callable and signature, is
idempotent, and returns the same session without changing its ownership or
`close()` behavior. New code that needs session exception translation uses
`ExceptionTranslatedSession` and keeps lifecycle and state operations on the
underlying session.

A configured session translator runs at most once per call at its boundary.
The session layer has no built-in translation, so `default` is always `None`;
returning `None` or the original exception lets the original propagate. Status
exceptions from `response.raise_for_status()` are outside translated session
calls and are not handled by a session translator. If a session already has a
compatibility in-place translator and is then wrapped in an
`ExceptionTranslatedSession`, the in-place translator runs first and the
wrapper translator receives the resulting exception; using both should be
deliberate. When such an in-place translated session is used by a page or file
with its own translator, the exception escaping the session is then passed to
the outer page/file translator. An `ExceptionTranslatedSession` view itself is
not passed to page or file objects.
