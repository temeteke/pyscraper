import logging
from functools import lru_cache
from threading import RLock

from fake_useragent import UserAgent

from pyscraper.cookies.model import (
    CookieInput,
    CookieJar,
    coerce_cookie_jar,
)
from pyscraper.cookies.session_store import (
    read_session_cookie_jar,
    transform_session_cookie_jar,
)

logger = logging.getLogger(__name__)


@lru_cache(maxsize=8)
def _make_user_agent(cls):
    """Build (and cache) a desktop UserAgent for the given class.

    Keyed by class so test patches (``mocker.patch(...UserAgent)`` install
    a fresh ``MagicMock`` per test) never observe a stale cached instance,
    while production use keeps a single shared instance.
    """
    return cls(platforms="desktop")


def _get_user_agent():
    """Return the shared desktop UserAgent, created lazily (import stays offline)."""
    return _make_user_agent(UserAgent)


class HTTPSessionMixin:
    """Backend-independent HTTP session, header, and cookie state management."""

    def _create_session(self):
        raise NotImplementedError

    def _should_inject_default_user_agent(self):
        return True

    def _current_cookie_url(self):
        response = getattr(self, "response", None)
        if response is not None:
            response_url = getattr(response, "url", None)
            if isinstance(response_url, str) and response_url:
                return response_url
        return getattr(self, "request_url", None)

    def _init_cookies(self, cookies: CookieInput = None, *, url=None):
        if url is None:
            url = getattr(self, "request_url", None)
        self._cookie_jar = coerce_cookie_jar(cookies, url=url)
        self._cookie_session = None
        self._owned_session = None
        self._cookie_lock = RLock()

    def _ensure_cookie_state(self):
        if not hasattr(self, "_cookie_jar"):
            self._cookie_jar = CookieJar()
        if not hasattr(self, "_cookie_lock"):
            self._cookie_lock = RLock()
        if not hasattr(self, "_cookie_session"):
            self._cookie_session = None
        if not hasattr(self, "_owned_session"):
            self._owned_session = None

    def _harvest_session_cookies(self):
        self._ensure_cookie_state()
        session = getattr(self, "session", None)
        if session is None:
            return
        incoming = self._cookies_from_session(session)
        if incoming is not None:
            self._cookie_jar.replace(incoming)

    def _cookies_from_session(self, session):
        return read_session_cookie_jar(session, url=self._current_cookie_url())

    def _bind_session_cookies(self):
        """Merge the object's jar with a newly attached session's cookies."""
        self._ensure_cookie_state()
        session = self.session

        def merge_into(merged):
            for cookie in self._cookie_jar:
                merged.add(cookie)
            return merged

        merged = transform_session_cookie_jar(session, merge_into, url=self._current_cookie_url())
        if merged is not None:
            self._cookie_jar.replace(merged)
        self._cookie_session = session

    def _refresh_cookie_jar(self):
        self._ensure_cookie_state()
        if self.session is not None and getattr(self, "_cookie_session", None) is self.session:
            self._harvest_session_cookies()
        return self._cookie_jar

    def _replace_cookie_jar(self, cookies: CookieInput):
        self._ensure_cookie_state()
        with self._cookie_lock:
            self._cookie_jar.replace(coerce_cookie_jar(cookies, url=self._current_cookie_url()))

    def open_session(self):
        self._ensure_cookie_state()
        with self._cookie_lock:
            if self._owned_session is not None and self._owned_session is not self.session:
                old_session = self._owned_session
                try:
                    incoming = self._cookies_from_session(old_session)
                    if incoming is not None:
                        for cookie in incoming:
                            self._cookie_jar.add(cookie)
                except Exception:
                    logger.debug("Failed to harvest replaced session cookies", exc_info=True)
                finally:
                    try:
                        old_session.close()
                    except Exception:
                        logger.debug("Failed to close replaced session", exc_info=True)
                    self._owned_session = None
            if self.session is None:
                self.session = self._create_session()
                if self._should_inject_default_user_agent():
                    self.session.headers["User-Agent"] = _get_user_agent().random
                self._owned_session = self.session

            if self._should_inject_default_user_agent() and not self.session.headers.get(
                "User-Agent"
            ):
                self.session.headers["User-Agent"] = _get_user_agent().random

            self.session.headers.update(self.request_headers)

            if getattr(self, "_cookie_session", None) is not self.session:
                self._bind_session_cookies()

    def _abort_open_session(self):
        self._ensure_cookie_state()
        with self._cookie_lock:
            owned = self._owned_session
            try:
                if self.session is not None and self.session is owned:
                    try:
                        self.session.close()
                    except Exception:
                        logger.debug("Failed to close session", exc_info=True)
                    self.session = None
                    owned = None
                if owned is not None and owned is not self.session:
                    try:
                        owned.close()
                    except Exception:
                        logger.debug("Failed to close owned session", exc_info=True)
            finally:
                self._owned_session = None
                self._cookie_session = None

    def close_session(self):
        self._ensure_cookie_state()
        with self._cookie_lock:
            owned = self._owned_session
            current = self.session
            if owned is not None and owned is not current:
                try:
                    incoming = self._cookies_from_session(owned)
                    if incoming is not None:
                        for cookie in incoming:
                            self._cookie_jar.add(cookie)
                except Exception:
                    logger.debug("Failed to harvest replaced session cookies", exc_info=True)
                try:
                    owned.close()
                except Exception:
                    logger.debug("Failed to close replaced session", exc_info=True)
                self._owned_session = None
                owned = None

            if current is not None and getattr(self, "_cookie_session", None) is current:
                self._harvest_session_cookies()

            if current is not None and current is owned:
                try:
                    current.close()
                except Exception:
                    logger.debug("Failed to close session", exc_info=True)
                finally:
                    self.session = None
                    self._cookie_session = None
                    self._owned_session = None

    def _session_is_active(self):
        session = self.session
        return session is not None and getattr(self, "_cookie_session", None) is session

    @property
    def headers(self):
        if self.session is None:
            return dict(self.request_headers)
        headers = dict(self.session.headers)
        headers.update(self.request_headers)
        return headers

    @headers.setter
    def headers(self, headers):
        self._ensure_cookie_state()
        with self._cookie_lock:
            previous = self.request_headers
            self.request_headers = dict(headers) if headers else {}

            if self._session_is_active():
                for key in previous:
                    if key.lower() == "user-agent":
                        continue
                    if key not in self.request_headers:
                        self.session.headers.pop(key, None)
                self.session.headers.update(self.request_headers)

    @property
    def cookies(self) -> CookieJar:
        """Return a detached canonical copy of the current cookies."""
        self._ensure_cookie_state()
        with self._cookie_lock:
            return self._refresh_cookie_jar().copy()

    @property
    def user_agent(self):
        for key, value in self.headers.items():
            if str(key).lower() == "user-agent":
                return value
        return None
