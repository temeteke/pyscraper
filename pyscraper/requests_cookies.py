from contextlib import nullcontext

from requests.cookies import RequestsCookieJar

from pyscraper.cookies import CookieJar, HostOnlyCookiePolicy, _cookie_to_http_cookie


class ScopedRequestsCookieJar(RequestsCookieJar):
    """Requests cookie jar using :class:`HostOnlyCookiePolicy` by default."""

    def __init__(self):
        super().__init__()
        self.set_policy(HostOnlyCookiePolicy())


def to_requests_jar(jar: CookieJar) -> RequestsCookieJar:
    """Convert a canonical :class:`CookieJar` to a scoped requests jar."""
    result = ScopedRequestsCookieJar()
    for cookie in jar:
        result.set_cookie(_cookie_to_http_cookie(cookie))
    return result


def _scope_prepared_cookies(prepared, keep_existing_header=False):
    source = getattr(prepared, "_cookies", None)
    if source is None:
        return
    scoped = ScopedRequestsCookieJar()
    lock = getattr(source, "_cookies_lock", None)
    with lock if lock is not None else nullcontext():
        cookies = list(source)
    for cookie in cookies:
        scoped.set_cookie(cookie)
    prepared._cookies = scoped
    if not keep_existing_header:
        prepared.headers.pop("Cookie", None)
        prepared.prepare_cookies(scoped)
