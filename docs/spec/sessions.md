# Session specification

Session lifecycle, cookie policy ownership, factories, adoption, and extension
points shared by the HTTP page backends and file handlers.

Implementation: the [`pyscraper/session/`](../../pyscraper/session) package
([`cookies.py`](../../pyscraper/session/cookies.py),
[`state.py`](../../pyscraper/session/state.py),
[`lifecycle.py`](../../pyscraper/session/lifecycle.py),
[`requests.py`](../../pyscraper/session/requests.py),
[`curl_cffi.py`](../../pyscraper/session/curl_cffi.py), and the public
[`__init__.py`](../../pyscraper/session/__init__.py)).
The legacy `pyscraper.requests` and `pyscraper.sessions` module paths are
deprecated compatibility shims.

## Shared session lifecycle

`HTTPSessionLifecycleMixin` owns the consumer-side HTTP session lifecycle,
request headers, and default User-Agent handling, and delegates canonical
cookie state to `SessionCookieState`. `RequestsMixin` subclasses
it to supply a requests session factory; `WebFile`, `HlsFile`, and
`WebPageRequests` use `RequestsMixin`, while `WebPageCurlCffi` uses
`HTTPSessionLifecycleMixin` directly.

Owned requests sessions apply `HostOnlyCookiePolicy` when preparing each
request. For curl_cffi, request/redirect/cookie matching is delegated to
curl_cffi/libcurl; pyscraper converts the canonical jar into curl_cffi's
container and synchronizes response metadata. Owned curl_cffi sessions also
avoid injecting the default User-Agent when `impersonate=` is active so
impersonation headers are not overridden.

Request headers are merged into the session's header mapping without replacing
the container. Existing keys that differ only by case from an incoming header
are removed before applying the incoming value, so external sessions with
case-sensitive header mappings do not retain duplicate `user-agent` /
`User-Agent` entries. Unrelated session headers stay intact, the container's
identity and normal mapping operations (`update()`, item access, `pop()`) are
preserved, and the same case-insensitive merge is used by `open_session()`, the
`headers` property setter, and its effective-header getter. Default User-Agent
presence is also detected case-insensitively. This applies to both owned and
borrowed sessions; pyscraper does not prevent external code from adding
case-only duplicates later through direct container updates.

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

pyscraper-owned sessions mix in `SessionCookieMixin`, which provides:

```python
jar = session.read_cookie_jar(url=None, domain=None)
updated = session.transform_cookie_jar(transform, url=None, domain=None)
```

`transform` receives a detached canonical `CookieJar` and returns its
replacement. The transport cookie lock is held from snapshot creation through
write-back; callback errors leave the session unchanged, and write failures
restore the previous cookies. The existing `session.cookies` container (and
curl_cffi's nested `.jar`) keeps its identity and cookie attributes.

External sessions of the known types cannot have methods added implicitly.
Use `read_session_cookie_jar(session, ...)` and
`transform_session_cookie_jar(session, ...)` from `pyscraper` or
`pyscraper.session`; they resolve the same known-type adapters. A custom
session class can inherit `pyscraper.session.requests.Session`, inherit
`SessionCookieMixin` alongside a known transport base, or remain a plain known
subclass and use the helpers without gaining methods. Session factories return
custom `session_class` values unchanged.

Direct construction is the standard Python API when no setup options are
needed:

```python
from pyscraper.session.requests import Session
from pyscraper.session.curl_cffi import Session as CurlCffiSession

session = Session()
curl_session = CurlCffiSession(impersonate="chrome124")
```

The old `PyscraperRequestsSession` and `PyscraperCurlCffiSession` names remain
as deprecated aliases that return the same canonical classes.

`CookieStore` remains the separate explicit hook for custom wrappers that only
need response-cookie attribute synchronization via
`sync_response_cookies(..., store=...)`; it is not discovered or used as a
session cookie adapter. See [Cookies](cookies.md).

## Adoption and factories

Session factories provide optional setup helpers and extension points; direct
session construction remains available without them:

```python
from pyscraper import (
    CookieStore,
    adopt_cookie_policy,
    create_curl_cffi_session,
    create_requests_session,
    mark_cookie_attributes,
    sync_response_cookies,
)

adopt_cookie_policy(external_requests_session)
session = create_requests_session(response_class=MyResponse)
curl_session = create_curl_cffi_session(impersonate="chrome124")
mark_cookie_attributes(response, session.cookies)
# Custom wrappers may pass an explicit CookieStore:
# sync_response_cookies(wrapper, response, store=my_store)
```

`adopt_cookie_policy(session)` explicitly adopts an external `requests.Session`,
preserving its class, cookie container identity, custom request preparation, and
ownership, and installs pyscraper's host-only requests cookie policy plus
response-attribute marking. It is idempotent and returns the same session;
first adoption rejects sessions containing domainless cookies.

`create_requests_session()` defaults to `pyscraper.session.requests.Session`
and adds `response_class` / adapter factories and initial cookie/header setup.
`create_curl_cffi_session()` defaults to `pyscraper.session.curl_cffi.Session`
and returns custom `session_class` values unchanged. Both default classes
provide the session cookie methods; plain known subclasses passed by callers
work with the module-level cookie helpers.

`mark_cookie_attributes()` and `sync_response_cookies()` synchronize
attributes on cookies already stored by the transport (including clearing
attributes absent from the latest response); see [Cookies](cookies.md).

## Exception translators

Exception translators use the public `ExceptionTranslator` callback type:
`(exc, default) -> Exception | None`. Returning an exception raises it with
the original exception as `__cause__`; returning `None` keeps that layer's
default behavior. See [Errors](errors.md) for the type and built-in rules.

HTTP `WebPage` backends (requests / curl_cffi), `WebFile`, and `HlsFile` accept
an explicit `exception_translator=` constructor argument (covering HTTP
request/status/read translation and HLS resource requests; not
Selenium/Playwright).

Raw sessions can configure translation without replacing `session.request`
directly:

```python
from pyscraper import adopt_exception_translator

adopt_exception_translator(session, translator)
```

The helper wraps and preserves the session's current `request` callable and
signature, is idempotent, and returns the same session without changing its
ownership or `close()` behavior. Reapplying it updates the translator without
stacking wrappers; passing `None` removes an installed wrapper or leaves an
unadapted session unchanged. `create_requests_session()`,
`create_curl_cffi_session()`, and the owned
`pyscraper.session.requests.Session` /
`pyscraper.session.curl_cffi.Session` constructors accept
`exception_translator=` and delegate to the same helper.

Session translators run once when the session's public request call raises an
exception. The session layer has no built-in translation, so `default` is
always `None`; returning `None` or the original exception lets the original
propagate. Status exceptions from `response.raise_for_status()` are outside
`session.request()` and are not handled by a session translator. When a
translated session is used by a page or file with its own translator, the
exception escaping the session is then passed to the outer page/file
translator. See [Errors](errors.md).
