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

from pyscraper.cookies.containers import (
    replace_http_cookies,
    resolve_cookie_lock,
    write_cookie_container,
)
from pyscraper.cookies.model import CookieJar, coerce_cookie_jar, is_http_cookie_jar


class UnsupportedCookieSessionError(TypeError):
    """Raised when a session has no supported cookie storage for the operation."""


def _unsupported(session, detail="has no supported cookie container"):
    return UnsupportedCookieSessionError(f"Session {type(session).__name__} {detail}")


class _LockedCookieJarAdapter:
    """Read and atomically replace cookies in a lockable stdlib-compatible jar."""

    def __init__(self, session, jar):
        self.jar = jar
        self.lock = resolve_cookie_lock(jar, getattr(session, "cookies", None))
        if self.lock is None:
            raise _unsupported(session, "has no lockable cookie container")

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
            replace_http_cookies(self.jar, updated)
        return updated


def _resolve_session_cookie_adapter(session):
    if isinstance(session, RequestsSession):
        jar = getattr(session, "cookies", None)
        if not isinstance(jar, RequestsCookieJar):
            raise _unsupported(session, "has no supported requests cookie container")
        return _LockedCookieJarAdapter(session, jar)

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
            return _LockedCookieJarAdapter(session, jar)

    raise _unsupported(session)


class SessionCookieMixin:
    """Public cookie-access methods for pyscraper HTTP sessions.

    Mix this into a known ``requests.Session`` or
    ``curl_cffi.requests.Session`` subclass to expose the session methods.
    External sessions of those known types can instead use the module-level
    helpers without adding methods to them.
    """

    def read_cookie_jar(self, *, url=None, domain=None) -> CookieJar:
        """Return a detached canonical snapshot of this session's cookies."""
        return _resolve_session_cookie_adapter(self).read(url=url, domain=domain)

    def transform_cookie_jar(self, transform, *, url=None, domain=None) -> CookieJar:
        """Atomically update this session's cookies under its transport lock."""
        return _resolve_session_cookie_adapter(self).transform(transform, url=url, domain=domain)


def read_session_cookie_jar(session, *, url=None, domain=None) -> CookieJar:
    """Return a detached :class:`CookieJar` read from a known session.

    Supports pyscraper-owned sessions and external ``requests.Session`` /
    ``curl_cffi.requests.Session`` subclasses. Reads jar-backed containers under
    the transport cookie lock. Domainless stored cookies need ``url`` or
    ``domain`` to bind their entries. Raises
    :class:`UnsupportedCookieSessionError` for unknown sessions or unsupported
    cookie containers.
    """
    return _resolve_session_cookie_adapter(session).read(url=url, domain=domain)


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
    return _resolve_session_cookie_adapter(session).transform(transform, url=url, domain=domain)


def apply_cookie_jar(session, cookies, *, url=None, domain=None) -> CookieJar:
    """Replace a session's cookies while preserving cookie attributes.

    Jar-backed containers preserve attributes and same-name
    cookies from different domains or paths. Plain mappings store names and
    values only, so they cannot retain those attributes or separate scopes;
    mapping inputs are bound as host-only cookies using ``url`` or ``domain``.
    The session's cookie container object is kept whenever possible. The
    returned snapshot is detached from the session. This never installs a
    request-policy wrapper on the session.
    """
    jar = coerce_cookie_jar(cookies, url=url, domain=domain)
    try:
        written = write_cookie_container(getattr(session, "cookies", None), jar)
    except (AttributeError, TypeError) as e:
        raise UnsupportedCookieSessionError(
            f"Session {type(session).__name__} has no writable cookies container"
        ) from e
    if not written:
        raise UnsupportedCookieSessionError(
            f"Session {type(session).__name__} has no writable cookies container"
        )
    return jar.copy()


__all__ = [
    "SessionCookieMixin",
    "UnsupportedCookieSessionError",
    "apply_cookie_jar",
    "read_session_cookie_jar",
    "transform_session_cookie_jar",
]
