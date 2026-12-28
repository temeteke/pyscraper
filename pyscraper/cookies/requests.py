from requests.cookies import RequestsCookieJar

from .model import CookieJar, HostOnlyCookiePolicy, cookie_to_http_cookie


def to_requests_jar(jar: CookieJar) -> RequestsCookieJar:
    """Convert a canonical :class:`CookieJar` to a host-only requests jar."""
    result = RequestsCookieJar()
    result.set_policy(HostOnlyCookiePolicy())
    for cookie in jar:
        result.set_cookie(cookie_to_http_cookie(cookie))
    return result
