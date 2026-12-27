import logging
from functools import lru_cache

from fake_useragent import UserAgent

from pyscraper.cookies.model import CookieInput, CookieJar
from pyscraper.session.state import SessionCookieState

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


def _header_name(key):
    return str(key).lower()


def _find_header(container, name):
    target = _header_name(name)
    for key, value in container.items():
        if _header_name(key) == target:
            return value
    return None


def _merge_headers(container, headers):
    """Apply headers while removing case-only collisions in the target."""
    if not headers:
        return
    incoming = {}
    for key, value in headers.items():
        lower = _header_name(key)
        for existing in [name for name in incoming if _header_name(name) == lower]:
            del incoming[existing]
        incoming[key] = value

    incoming_lower = {_header_name(key) for key in incoming}
    for key in [name for name in list(container.keys()) if _header_name(name) in incoming_lower]:
        container.pop(key, None)
    container.update(incoming)


def _remove_headers(container, names):
    targets = {_header_name(name) for name in names}
    for key in [name for name in list(container.keys()) if _header_name(name) in targets]:
        container.pop(key, None)


class HTTPSessionLifecycleMixin:
    """Consumer-side HTTP session lifecycle, header, and cookie state."""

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
        self._ensure_cookie_state()
        self._cookie_state.initialize(cookies, url=url)
        self._owned_session = None

    def _ensure_cookie_state(self):
        if not hasattr(self, "_cookie_state"):
            self._cookie_state = SessionCookieState()
        if not hasattr(self, "_owned_session"):
            self._owned_session = None

    @property
    def _cookie_jar(self):
        self._ensure_cookie_state()
        return self._cookie_state.jar

    @_cookie_jar.setter
    def _cookie_jar(self, value):
        self._ensure_cookie_state()
        self._cookie_state.jar = value

    @property
    def _cookie_session(self):
        self._ensure_cookie_state()
        return self._cookie_state.session

    @_cookie_session.setter
    def _cookie_session(self, value):
        self._ensure_cookie_state()
        self._cookie_state.session = value

    @property
    def _cookie_lock(self):
        self._ensure_cookie_state()
        return self._cookie_state.lock

    def _harvest_session_cookies(self):
        self._ensure_cookie_state()
        session = getattr(self, "session", None)
        if session is None:
            return
        self._cookie_state.harvest(session, url=self._current_cookie_url())

    def _cookies_from_session(self, session):
        self._ensure_cookie_state()
        return self._cookie_state.read_session(session, url=self._current_cookie_url())

    def _bind_session_cookies(self):
        """Merge the object's jar with a newly attached session's cookies."""
        self._ensure_cookie_state()
        self._cookie_state.bind(self.session, url=self._current_cookie_url())

    def _refresh_cookie_jar(self):
        self._ensure_cookie_state()
        return self._cookie_state.refresh(
            getattr(self, "session", None), url=self._current_cookie_url()
        )

    def _replace_cookie_jar(self, cookies: CookieInput):
        self._ensure_cookie_state()
        self._cookie_state.replace(cookies, url=self._current_cookie_url())

    def _harvest_replaced_session(self, session):
        try:
            incoming = self._cookies_from_session(session)
            if incoming is not None:
                for cookie in incoming:
                    self._cookie_jar.add(cookie)
        except Exception:
            logger.debug("Failed to harvest replaced session cookies", exc_info=True)
        self._close_session_safely(session)
        self._owned_session = None

    @staticmethod
    def _close_session_safely(session):
        try:
            session.close()
        except Exception:
            logger.debug("Failed to close owned session", exc_info=True)

    def open_session(self):
        self._ensure_cookie_state()
        with self._cookie_lock:
            if self._owned_session is not None and self._owned_session is not self.session:
                self._harvest_replaced_session(self._owned_session)
            if self.session is None:
                self.session = self._create_session()
                if self._should_inject_default_user_agent():
                    _merge_headers(
                        self.session.headers,
                        {"User-Agent": _get_user_agent().random},
                    )
                self._owned_session = self.session

            if self._should_inject_default_user_agent() and not _find_header(
                self.session.headers, "User-Agent"
            ):
                _merge_headers(
                    self.session.headers,
                    {"User-Agent": _get_user_agent().random},
                )

            _merge_headers(self.session.headers, self.request_headers)

            if getattr(self, "_cookie_session", None) is not self.session:
                self._bind_session_cookies()

    def _abort_open_session(self):
        self._ensure_cookie_state()
        with self._cookie_lock:
            owned = self._owned_session
            try:
                if self.session is not None and self.session is owned:
                    self._close_session_safely(self.session)
                    self.session = None
                    owned = None
                if owned is not None and owned is not self.session:
                    self._close_session_safely(owned)
            finally:
                self._owned_session = None
                self._cookie_session = None

    def close_session(self):
        self._ensure_cookie_state()
        with self._cookie_lock:
            owned = self._owned_session
            current = self.session
            if owned is not None and owned is not current:
                self._harvest_replaced_session(owned)
                owned = None

            if current is not None and getattr(self, "_cookie_session", None) is current:
                self._harvest_session_cookies()

            if current is not None and current is owned:
                self._close_session_safely(current)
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
        _merge_headers(headers, self.request_headers)
        return headers

    @headers.setter
    def headers(self, headers):
        self._ensure_cookie_state()
        with self._cookie_lock:
            previous = self.request_headers
            self.request_headers = dict(headers) if headers else {}

            if self._session_is_active():
                desired_lower = {_header_name(key) for key in self.request_headers}
                _remove_headers(
                    self.session.headers,
                    [
                        key
                        for key in previous
                        if _header_name(key) != "user-agent"
                        and _header_name(key) not in desired_lower
                    ],
                )
                _merge_headers(self.session.headers, self.request_headers)

    @property
    def cookies(self) -> CookieJar:
        """Return a detached canonical copy of the current cookies."""
        self._ensure_cookie_state()
        return self._cookie_state.snapshot(
            getattr(self, "session", None), url=self._current_cookie_url()
        )

    @property
    def user_agent(self):
        for key, value in self.headers.items():
            if str(key).lower() == "user-agent":
                return value
        return None
