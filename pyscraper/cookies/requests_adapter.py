from contextlib import nullcontext

from requests.cookies import RequestsCookieJar

from .model import CookieJar, HostOnlyCookiePolicy, cookie_to_http_cookie


class HostOnlyRequestsCookieJar(RequestsCookieJar):
    """Requests cookie jar using :class:`HostOnlyCookiePolicy` by default."""

    def __init__(self):
        super().__init__()
        self.set_policy(HostOnlyCookiePolicy())


def to_requests_jar(jar: CookieJar) -> RequestsCookieJar:
    """Convert a canonical :class:`CookieJar` to a host-only requests jar."""
    result = HostOnlyRequestsCookieJar()
    for cookie in jar:
        result.set_cookie(cookie_to_http_cookie(cookie))
    return result


def _apply_host_only_cookie_policy(prepared, keep_existing_header=False):
    source = getattr(prepared, "_cookies", None)
    if source is None:
        return
    host_only = HostOnlyRequestsCookieJar()
    lock = getattr(source, "_cookies_lock", None)
    with lock if lock is not None else nullcontext():
        cookies = list(source)
    for cookie in cookies:
        host_only.set_cookie(cookie)
    prepared._cookies = host_only
    if not keep_existing_header:
        prepared.headers.pop("Cookie", None)
        prepared.prepare_cookies(host_only)
