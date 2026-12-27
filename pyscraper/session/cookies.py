"""Session-owned cookie access for known HTTP transports.

pyscraper's canonical :class:`CookieJar` is a value object. Reading and atomically
updating cookies stored by a transport session is the session's responsibility:
the built-in requests and curl_cffi adapters below know each transport's cookie
container, lock, and write-back rules. Unknown sessions are rejected instead of
being guessed from arbitrary ``.cookies`` attributes.
"""

from __future__ import annotations

import sys

from requests.cookies import RequestsCookieJar
from requests.sessions import Session as RequestsSession

from pyscraper.cookies.legacy_containers import (
    read_legacy_cookie_jar,
    transform_legacy_cookie_jar,
)
from pyscraper.cookies.model import CookieJar, is_http_cookie_jar
from pyscraper.cookies.store import (
    UnsupportedCookieSessionError,
    prepare_http_cookies,
    replace_http_cookie_jar,
)


def _unsupported(session, detail="has no supported cookie container"):
    return UnsupportedCookieSessionError(f"Session {type(session).__name__} {detail}")


def _jar_lock(session, jar):
    lock = getattr(jar, "_cookies_lock", None)
    if lock is None or not (hasattr(lock, "__enter__") and hasattr(lock, "__exit__")):
        raise _unsupported(session, "has no lockable cookie container")
    return lock


class _NativeJarCookieAdapter:
    """Read and atomically replace cookies in a lockable stdlib-compatible jar."""

    def __init__(self, session, jar):
        self.session = session
        self.jar = jar
        self.lock = _jar_lock(session, jar)

    def read(self, *, url=None, domain=None) -> CookieJar:
        with self.lock:
            return CookieJar.from_http_cookiejar(self.jar, url=url, domain=domain)

    def transform(self, transform, *, url=None, domain=None) -> CookieJar:
        with self.lock:
            snapshot = CookieJar.from_http_cookiejar(self.jar, url=url, domain=domain)
            updated = transform(snapshot)
            if not isinstance(updated, CookieJar):
                raise TypeError(
                    f"Cookie transform must return CookieJar, got {type(updated).__name__}"
                )
            prepared = prepare_http_cookies(updated)
            replace_http_cookie_jar(self.jar, prepared)
        return updated


class _RequestsCookieAdapter(_NativeJarCookieAdapter):
    pass


class _CurlCffiCookieAdapter(_NativeJarCookieAdapter):
    pass


class _LegacySessionCookieAdapter:
    """Fallback adapter for legacy structural cookie containers."""

    def __init__(self, session):
        self.session = session

    def read(self, *, url=None, domain=None):
        return read_legacy_cookie_jar(self.session, url=url, domain=domain)

    def transform(self, transform, *, url=None, domain=None):
        return transform_legacy_cookie_jar(self.session, transform, url=url, domain=domain)


def _resolve_known_session_cookie_adapter(session):
    if isinstance(session, RequestsSession):
        jar = getattr(session, "cookies", None)
        if not isinstance(jar, RequestsCookieJar):
            raise _unsupported(session, "has no supported requests cookie container")
        return _RequestsCookieAdapter(session, jar)

    curl_module = sys.modules.get("curl_cffi.requests")
    if curl_module is not None:
        curl_session = getattr(curl_module, "Session", None)
        curl_cookies = getattr(curl_module, "Cookies", None)
        if (
            isinstance(curl_session, type)
            and isinstance(curl_cookies, type)
            and isinstance(session, curl_session)
        ):
            cookies = getattr(session, "cookies", None)
            if not isinstance(cookies, curl_cookies):
                raise _unsupported(session, "has no supported curl_cffi cookie container")
            jar = getattr(cookies, "jar", None)
            if not is_http_cookie_jar(jar):
                raise _unsupported(session, "has no supported curl_cffi cookie jar")
            return _CurlCffiCookieAdapter(session, jar)

    raise _unsupported(session)


def resolve_session_cookie_adapter(session, *, allow_legacy=False):
    """Return the cookie adapter for a session.

    Known requests and curl_cffi sessions use the canonical transport adapters.
    With ``allow_legacy=True``, other sessions (or known sessions whose cookie
    container is unsupported) fall back to the legacy structural cookie
    container adapter used by page/file cookie state. Public session cookie
    helpers leave it disabled so unknown sessions raise
    :class:`UnsupportedCookieSessionError`.
    """
    try:
        return _resolve_known_session_cookie_adapter(session)
    except UnsupportedCookieSessionError:
        if allow_legacy:
            return _LegacySessionCookieAdapter(session)
        raise


class SessionCookieMixin:
    """Public cookie-access methods for pyscraper HTTP sessions.

    Mix this into a known ``requests.Session`` or
    ``curl_cffi.requests.Session`` subclass to expose the session methods.
    External sessions of those known types can instead use the module-level
    helpers without adding methods to them.
    """

    def read_cookie_jar(self, *, url=None, domain=None) -> CookieJar:
        """Return a detached canonical snapshot of this session's cookies."""
        return resolve_session_cookie_adapter(self).read(url=url, domain=domain)

    def transform_cookie_jar(self, transform, *, url=None, domain=None) -> CookieJar:
        """Atomically update this session's cookies under its transport lock."""
        return resolve_session_cookie_adapter(self).transform(transform, url=url, domain=domain)


def read_session_cookie_jar(session, *, url=None, domain=None) -> CookieJar:
    """Return a detached :class:`CookieJar` read from a known session.

    Supports pyscraper-owned sessions and external ``requests.Session`` /
    ``curl_cffi.requests.Session`` subclasses. Reads jar-backed containers under
    the transport cookie lock. Domainless stored cookies need ``url`` or
    ``domain`` to bind their entries. Raises
    :class:`UnsupportedCookieSessionError` for unknown sessions or unsupported
    cookie containers.
    """
    return resolve_session_cookie_adapter(session).read(url=url, domain=domain)


def transform_session_cookie_jar(session, transform, *, url=None, domain=None) -> CookieJar:
    """Atomically update a known session's cookies and return the resulting jar.

    ``transform`` receives a detached snapshot and returns its replacement as a
    :class:`CookieJar`. The transport cookie lock is held from snapshot creation
    through write-back, and the existing cookie container identity and cookie
    attributes are preserved. Callback errors leave the session unchanged and
    write failures restore the previous cookies. Raises
    :class:`UnsupportedCookieSessionError` for unknown sessions, unsupported
    containers, or containers without a usable transport lock.
    """
    return resolve_session_cookie_adapter(session).transform(transform, url=url, domain=domain)


__all__ = [
    "SessionCookieMixin",
    "read_session_cookie_jar",
    "transform_session_cookie_jar",
]
