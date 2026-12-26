# Session specification

Session lifecycle, cookie policy ownership, factories, adoption, and extension
points shared by the HTTP page backends and file handlers.

Implementation: [`pyscraper/http_session.py`](../../pyscraper/http_session.py),
[`pyscraper/requests.py`](../../pyscraper/requests.py), and
[`pyscraper/sessions.py`](../../pyscraper/sessions.py).

## Shared session lifecycle

`HTTPSessionMixin` owns the backend-independent HTTP session lifecycle,
headers, cookies, and default User-Agent handling. `RequestsMixin` subclasses
it to supply a requests session factory; `WebFile`, `HlsFile`, and
`WebPageRequests` use `RequestsMixin`, while `WebPageCurlCffi` uses
`HTTPSessionMixin` directly.

Owned requests sessions apply `HostOnlyCookiePolicy` when preparing each
request. For curl_cffi, request/redirect/cookie matching is delegated to
curl_cffi/libcurl; pyscraper converts the canonical jar into curl_cffi's
container and synchronizes response metadata. Owned curl_cffi sessions also
avoid injecting the default User-Agent when `impersonate=` is active so
impersonation headers are not overridden.

## Borrowed sessions

Sessions supplied through `session=` without `adopt_cookie_policy()` remain
borrowed transport: pyscraper reads and writes their cookies without replacing
`prepare_request`, changing their cookie policy, or guaranteeing outbound
host-only enforcement. `close()` never closes a borrowed session and keeps it
available for later `open()` / `exists()` calls. Sessions owned by pyscraper
are closed and detached on `close()`.

## Adoption and factories

Session factories and extension points are explicit:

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

`create_requests_session()` defaults to `PyscraperRequestsSession` and exposes
`response_class` / adapter factories while `create_curl_cffi_session()` is a
thin native curl_cffi factory.

`mark_cookie_attributes()` and `sync_response_cookies()` synchronize
attributes on cookies already stored by the transport (including clearing
attributes absent from the latest response); see [Cookies](cookies.md).

## Exception translators

Exception translators are explicit `exception_translator=` constructor
arguments on HTTP `WebPage` backends (requests / curl_cffi), `WebFile`, and
`HlsFile` (covering HTTP request/status/read translation and HLS resource
requests; not Selenium/Playwright). The callback receives `(exc, default)` and
returns the exception to raise; returning `None` keeps the built-in `default`
translation. See [Errors](errors.md) for the built-in translation rules.
