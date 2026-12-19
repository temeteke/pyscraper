import logging
import re
from collections.abc import Mapping
from contextlib import nullcontext
from functools import lru_cache
from http.cookiejar import CookieJar as HttpCookieJar
from threading import RLock
from urllib.parse import urlsplit

import requests
from fake_useragent import UserAgent
from requests.sessions import Session as RequestsSession

from pyscraper.cookies import (
    CookieDict,
    CookieInput,
    CookieJar,
    ScopedRequestsCookieJar,
    _cookie_to_http_cookie,
    _default_cookie_path,
    _normalize_host,
    coerce_cookie_jar,
)

logger = logging.getLogger(__name__)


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


def _replace_http_cookie_jar(raw, cookies):
    old = list(raw)
    try:
        raw.clear()
        for cookie in cookies:
            raw.set_cookie(cookie)
    except Exception:
        raw.clear()
        for cookie in old:
            raw.set_cookie(cookie)
        raise


def _write_cookie_jar_to_session(session, jar: CookieJar):
    raw = getattr(session, "cookies", None)
    if isinstance(raw, HttpCookieJar):
        prepared = [_cookie_to_http_cookie(cookie) for cookie in jar]
        lock = getattr(raw, "_cookies_lock", None)
        with lock if lock is not None else nullcontext():
            _replace_http_cookie_jar(raw, prepared)
    elif isinstance(raw, Mapping):
        if hasattr(raw, "clear") and hasattr(raw, "update"):
            old = dict(raw)
            try:
                raw.clear()
                raw.update(jar.get_dict())
            except Exception:
                raw.clear()
                raw.update(old)
                raise
        else:
            session.cookies = jar.to_requests_jar()


def _get_set_cookie_headers(response):
    raw_headers = getattr(getattr(response, "raw", None), "headers", None)
    if raw_headers is not None and hasattr(raw_headers, "getlist"):
        try:
            values = raw_headers.getlist("Set-Cookie")
        except Exception:
            values = None
        if isinstance(values, (list, tuple)) and all(isinstance(v, str) for v in values):
            if values:
                return list(values)
    headers = getattr(response, "headers", None)
    if headers is not None and hasattr(headers, "get"):
        value = headers.get("Set-Cookie")
        if isinstance(value, str) and value:
            return re.split(r",\s*(?=[^;,=]+=)", value)
        if isinstance(value, (list, tuple)):
            return [v for v in value if isinstance(v, str)]
    return []


def _strip_quotes(value):
    value = str(value).strip()
    if len(value) >= 2 and value[0] == value[-1] == '"':
        value = value[1:-1]
    return value


def _parse_set_cookie_header(header):
    parts = str(header).split(";")
    if not parts:
        return None
    first = parts[0]
    if "=" not in first:
        return None
    name, value = first.split("=", 1)
    name = name.strip()
    if not name:
        return None
    attributes = {}
    for part in parts[1:]:
        if "=" in part:
            key, attr_value = part.split("=", 1)
            attributes[key.strip().lower()] = _strip_quotes(attr_value)
        else:
            attributes[part.strip().lower()] = True
    return name, value.strip(), attributes


def _cookie_values_equal(left, right):
    def normalize(value):
        value = str(value).strip()
        if len(value) >= 2 and value[0] == value[-1] == '"':
            value = value[1:-1]
        return value

    return normalize(left) == normalize(right)


def _mark_httponly_from_response(response, jar):
    if response is None or not isinstance(jar, HttpCookieJar):
        return
    history = getattr(response, "history", None)
    if not isinstance(history, (list, tuple)):
        history = []
    responses = list(history) + [response]
    lock = getattr(jar, "_cookies_lock", None)
    with lock if lock is not None else nullcontext():
        for resp in responses:
            resp_url = getattr(resp, "url", "") or ""
            parsed_url = urlsplit(resp_url)
            host = _normalize_host(parsed_url.hostname)
            for header in _get_set_cookie_headers(resp):
                parsed = _parse_set_cookie_header(header)
                if parsed is None:
                    continue
                name, value, attributes = parsed
                domain_attr = attributes.get("domain")
                path_attr = attributes.get("path")
                if isinstance(path_attr, str) and path_attr:
                    expected_path = path_attr
                else:
                    expected_path = _default_cookie_path(parsed_url.path or "/")
                expected_domain = (
                    _normalize_host(str(domain_attr).lstrip("."))
                    if isinstance(domain_attr, str) and domain_attr
                    else host
                )
                for cookie in jar:
                    if cookie.name != name:
                        continue
                    if cookie.path != expected_path:
                        continue
                    if not _cookie_values_equal(cookie.value, value):
                        continue
                    cookie_domain = _normalize_host((cookie.domain or "").lstrip("."))
                    if cookie_domain != expected_domain:
                        continue
                    is_domain_cookie = bool(
                        (cookie.domain or "").startswith(".")
                        or getattr(cookie, "domain_specified", False)
                        or getattr(cookie, "domain_initial_dot", False)
                    )
                    if isinstance(domain_attr, str) and domain_attr:
                        if not is_domain_cookie:
                            continue
                    elif is_domain_cookie:
                        continue
                    rest = getattr(cookie, "_rest", None)
                    if not isinstance(rest, dict):
                        continue
                    if "httponly" in attributes:
                        rest["HttpOnly"] = True
                    else:
                        rest.pop("HttpOnly", None)


def _install_scoped_cookie_policy(session):
    if not isinstance(session, RequestsSession):
        return False
    lock = getattr(session, "_pyscraper_cookie_policy_lock", None)
    if lock is None:
        lock = RLock()
        session._pyscraper_cookie_policy_lock = lock
    with lock:
        if getattr(session, "_pyscraper_scoped_cookie_policy", False):
            session._pyscraper_scoped_cookie_users += 1
            return True
        original_prepare_request = session.prepare_request

        def prepare_request(request):
            keep_header = any(str(key).lower() == "cookie" for key in request.headers) or any(
                str(key).lower() == "cookie" for key in session.headers
            )
            prepared = original_prepare_request(request)
            _scope_prepared_cookies(prepared, keep_existing_header=keep_header)
            return prepared

        session._pyscraper_scoped_cookie_policy = True
        session._pyscraper_scoped_cookie_users = 1
        session._pyscraper_had_prepare_request = "prepare_request" in session.__dict__
        session._pyscraper_original_prepare_request = session.__dict__.get("prepare_request")
        session._pyscraper_prepare_request_wrapper = prepare_request
        session.prepare_request = prepare_request
        return True


def _uninstall_scoped_cookie_policy(session):
    if not isinstance(session, RequestsSession):
        return
    lock = getattr(session, "_pyscraper_cookie_policy_lock", None)
    if lock is None:
        return
    with lock:
        if not getattr(session, "_pyscraper_scoped_cookie_policy", False):
            return
        users = getattr(session, "_pyscraper_scoped_cookie_users", 1) - 1
        if users > 0:
            session._pyscraper_scoped_cookie_users = users
            return
        wrapper = getattr(session, "_pyscraper_prepare_request_wrapper", None)
        if session.__dict__.get("prepare_request") is wrapper:
            if getattr(session, "_pyscraper_had_prepare_request", False):
                session.prepare_request = session._pyscraper_original_prepare_request
            else:
                session.__dict__.pop("prepare_request", None)
        for name in (
            "_pyscraper_scoped_cookie_policy",
            "_pyscraper_scoped_cookie_users",
            "_pyscraper_had_prepare_request",
            "_pyscraper_original_prepare_request",
            "_pyscraper_prepare_request_wrapper",
        ):
            session.__dict__.pop(name, None)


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


class RequestsMixin:
    def _init_cookies(self, cookies: CookieInput = None):
        self._cookie_jar = coerce_cookie_jar(cookies)
        self._cookie_session = None
        self._cookie_policy_session = None
        self._owned_session = None
        self._cookie_lock = RLock()

    def _ensure_cookie_state(self):
        if not hasattr(self, "_cookie_jar"):
            self._cookie_jar = CookieJar()
        if not hasattr(self, "_cookie_lock"):
            self._cookie_lock = RLock()
        if not hasattr(self, "_cookie_session"):
            self._cookie_session = None
        if not hasattr(self, "_cookie_policy_session"):
            self._cookie_policy_session = None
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

    @staticmethod
    def _cookies_from_session(session):
        raw = getattr(session, "cookies", None)
        if isinstance(raw, HttpCookieJar):
            lock = getattr(raw, "_cookies_lock", None)
            with lock if lock is not None else nullcontext():
                return CookieJar.from_http_cookiejar(raw)
        if isinstance(raw, Mapping):
            return CookieJar.from_mapping(raw)
        return None

    def _bind_session_cookies(self):
        """Merge the object's jar with a newly attached session's cookies."""
        self._ensure_cookie_state()
        session = self.session
        raw = getattr(session, "cookies", None)

        if isinstance(raw, HttpCookieJar):
            lock = getattr(raw, "_cookies_lock", None)
            with lock if lock is not None else nullcontext():
                merged = CookieJar.from_http_cookiejar(raw)
                unscoped_names = {
                    cookie.name for cookie in self._cookie_jar if cookie.domain is None
                }
                for name in unscoped_names:
                    merged.delete_name(name)
                for cookie in self._cookie_jar:
                    merged.add(cookie)
                prepared = [_cookie_to_http_cookie(cookie) for cookie in merged]
                _replace_http_cookie_jar(raw, prepared)
            self._cookie_jar.replace(merged)
        elif isinstance(raw, Mapping):
            merged = CookieJar.from_mapping(raw)
            unscoped_names = {cookie.name for cookie in self._cookie_jar if cookie.domain is None}
            for name in unscoped_names:
                merged.delete_name(name)
            for cookie in self._cookie_jar:
                merged.add(cookie)
            _write_cookie_jar_to_session(session, merged)
            self._cookie_jar.replace(merged)

        self._cookie_session = session

    def _sync_cookie_jar_to_session(self):
        session = getattr(self, "session", None)
        if session is None or getattr(self, "_cookie_session", None) is not session:
            return
        _write_cookie_jar_to_session(session, self._cookie_jar)

    def _on_cookie_view_changed(self, changed_names=None):
        self._ensure_cookie_state()
        with self._cookie_lock:
            session = getattr(self, "session", None)
            if session is None or getattr(self, "_cookie_session", None) is not session:
                return
            if changed_names is None:
                self._sync_cookie_jar_to_session()
                return
            raw = getattr(session, "cookies", None)
            if isinstance(raw, HttpCookieJar):
                lock = getattr(raw, "_cookies_lock", None)
                with lock if lock is not None else nullcontext():
                    current = CookieJar.from_http_cookiejar(raw)
                    for name in changed_names:
                        current.delete_name(name)
                        for cookie in self._cookie_jar:
                            if cookie.name == name:
                                current.add(cookie)
                    prepared = [_cookie_to_http_cookie(cookie) for cookie in current]
                    _replace_http_cookie_jar(raw, prepared)
                self._cookie_jar.replace(current)
            elif isinstance(raw, Mapping):
                current = CookieJar.from_mapping(raw)
                for name in changed_names:
                    current.delete_name(name)
                    for cookie in self._cookie_jar:
                        if cookie.name == name:
                            current.add(cookie)
                _write_cookie_jar_to_session(session, current)
                self._cookie_jar.replace(current)

    def _refresh_cookie_jar(self):
        self._ensure_cookie_state()
        if self.session is not None and getattr(self, "_cookie_session", None) is self.session:
            self._harvest_session_cookies()
        return self._cookie_jar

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
            if (
                self._cookie_policy_session is not None
                and self._cookie_policy_session is not self.session
            ):
                _uninstall_scoped_cookie_policy(self._cookie_policy_session)
                self._cookie_policy_session = None
            if self.session is None:
                self.session = requests.Session()
                self.session.headers["User-Agent"] = _get_user_agent().random
                self._owned_session = self.session

            if not self.session.headers.get("User-Agent"):
                self.session.headers["User-Agent"] = _get_user_agent().random

            self.session.headers.update(self.request_headers)
            if self._cookie_policy_session is not self.session:
                if _install_scoped_cookie_policy(self.session):
                    self._cookie_policy_session = self.session

            if getattr(self, "_cookie_session", None) is not self.session:
                self._bind_session_cookies()

    def _abort_open_session(self):
        self._ensure_cookie_state()
        with self._cookie_lock:
            try:
                if self._cookie_policy_session is not None:
                    _uninstall_scoped_cookie_policy(self._cookie_policy_session)
            finally:
                self._cookie_policy_session = None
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
            policy_session = self._cookie_policy_session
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
                if current is not None:
                    if getattr(self, "_cookie_session", None) is current:
                        self._harvest_session_cookies()
            finally:
                try:
                    if current is not None and current is owned:
                        try:
                            current.close()
                        except Exception:
                            logger.debug("Failed to close session", exc_info=True)
                        owned = None
                finally:
                    try:
                        if owned is not None:
                            owned.close()
                    except Exception:
                        logger.debug("Failed to close owned session", exc_info=True)
                    self.session = None
                    if policy_session is not None:
                        _uninstall_scoped_cookie_policy(policy_session)
                        self._cookie_policy_session = None
                    self._cookie_session = None
                    self._owned_session = None

    @property
    def headers(self):
        if self.session is None:
            return self.request_headers
        else:
            return dict(self.session.headers)

    @headers.setter
    def headers(self, headers):
        self._ensure_cookie_state()
        with self._cookie_lock:
            previous = self.request_headers
            self.request_headers = headers

            if self.session is not None:
                for key in previous:
                    if key.lower() == "user-agent":
                        continue
                    if key not in self.request_headers:
                        self.session.headers.pop(key, None)
                self.session.headers.update(self.request_headers)

    @property
    def cookie_jar(self) -> CookieJar:
        self._ensure_cookie_state()
        with self._cookie_lock:
            return self._refresh_cookie_jar().copy()

    @cookie_jar.setter
    def cookie_jar(self, cookies: CookieInput):
        self._ensure_cookie_state()
        with self._cookie_lock:
            self._cookie_jar.replace(coerce_cookie_jar(cookies))
            self._sync_cookie_jar_to_session()

    @property
    def cookies(self):
        self._ensure_cookie_state()
        with self._cookie_lock:
            return CookieDict(self._refresh_cookie_jar(), on_change=self._on_cookie_view_changed)

    @cookies.setter
    def cookies(self, cookies: CookieInput):
        self.cookie_jar = cookies

    @property
    def request_cookies(self):
        """Live compatibility dict view; prefer :attr:`cookie_jar` for attributes."""
        self._ensure_cookie_state()
        with self._cookie_lock:
            return CookieDict(self._refresh_cookie_jar(), on_change=self._on_cookie_view_changed)

    @request_cookies.setter
    def request_cookies(self, cookies: CookieInput):
        self._ensure_cookie_state()
        with self._cookie_lock:
            self._cookie_jar.replace(coerce_cookie_jar(cookies))
            self._sync_cookie_jar_to_session()

    @property
    def user_agent(self):
        return self.headers.get("User-Agent")
