import importlib
import logging
from urllib.parse import urljoin, urlsplit

from pyscraper.cookies.http_headers import _mark_cookie_attributes_from_response
from pyscraper.cookies.session_store import read_session_cookie_jar, write_session_cookie_jar
from pyscraper.http_session import HTTPSessionMixin
from pyscraper.webpage import (
    WebPage,
    WebPageConnectionError,
    WebPageError,
    WebPageTimeoutError,
)
from pyscraper.webpage_http import WebPageHTTPMixin

logger = logging.getLogger(__name__)

_CURL_CFFI_INSTALL_HINT = (
    "WebPageCurlCffi requires the optional 'curl-cffi' extra. "
    'Install it with: pip install "pyscraper[curl-cffi]"'
)
_MAX_REDIRECTS = 30
_REDIRECT_STATUSES = {301, 302, 303, 307, 308}
_DEFAULT_PORTS = {"http": 80, "https": 443}
_AUTH_HEADERS = ("Authorization", "Proxy-Authorization")


def _load_curl_cffi_requests():
    try:
        return importlib.import_module("curl_cffi.requests")
    except ImportError as exc:
        raise ImportError(_CURL_CFFI_INSTALL_HINT) from exc


def _cookie_key(cookie):
    return (cookie.name, cookie.domain or "", cookie.path, cookie.host_only)


def _should_strip_auth(old_url, new_url):
    """Match requests' credential stripping rules for redirects."""
    old = urlsplit(old_url)
    new = urlsplit(new_url)
    old_host = (old.hostname or "").lower()
    new_host = (new.hostname or "").lower()
    if old_host != new_host:
        return True

    old_scheme = (old.scheme or "").lower()
    new_scheme = (new.scheme or "").lower()
    old_port = old.port
    new_port = new.port
    if (
        old_scheme == "http"
        and old_port in (80, None)
        and new_scheme == "https"
        and new_port in (443, None)
    ):
        return False

    changed_port = old_port != new_port
    changed_scheme = old_scheme != new_scheme
    default_port = (_DEFAULT_PORTS.get(old_scheme), None)
    if not changed_scheme and old_port in default_port and new_port in default_port:
        return False
    return changed_port or changed_scheme


class WebPageCurlCffi(WebPageHTTPMixin, HTTPSessionMixin, WebPage):
    """HTTP page backend powered by the optional ``curl-cffi`` package."""

    def __init__(
        self,
        url,
        params: dict | None = None,
        encoding=None,
        headers: dict | None = None,
        cookies=None,
        session=None,
        timeout=10,
        impersonate=None,
    ):
        if session is not None and impersonate is not None:
            raise ValueError("session and impersonate cannot be used together")

        self._curl_requests = _load_curl_cffi_requests()
        self.impersonate = impersonate

        super().__init__(
            url,
            params=params,
            encoding=encoding,
            headers=headers,
            cookies=cookies,
            session=session,
            timeout=timeout,
        )

    def _create_session(self):
        kwargs = {}
        if self.impersonate is not None:
            kwargs["impersonate"] = self.impersonate
        return self._curl_requests.Session(**kwargs)

    def _should_inject_default_user_agent(self):
        return not self.impersonate and not getattr(
            getattr(self, "session", None), "impersonate", None
        )

    def _is_owned_session(self):
        return self._owned_session is not None and self.session is self._owned_session

    def _request_page(self):
        if self._is_owned_session():
            return self._request_owned_scoped()
        return self.session.get(self.request_url, timeout=self.timeout)

    def _translate_request_exception(self, exc):
        exceptions = self._curl_requests.exceptions
        if isinstance(exc, exceptions.ConnectionError):
            return WebPageConnectionError(exc)
        proxy_error = getattr(exceptions, "ProxyError", None)
        if proxy_error is not None and isinstance(exc, proxy_error):
            return WebPageConnectionError(exc)
        if isinstance(exc, exceptions.Timeout):
            return WebPageTimeoutError(exc)
        if isinstance(exc, exceptions.RequestException):
            return WebPageError(exc)
        return None

    def _after_response(self, response):
        if not self._is_owned_session():
            _mark_cookie_attributes_from_response(response, self.session.cookies)

    @staticmethod
    def _redirect_location(response):
        headers = getattr(response, "headers", None)
        if headers is None or not hasattr(headers, "get"):
            return None
        return headers.get("Location") or headers.get("location")

    def _request_owned_scoped(self):
        url = self.request_url
        history = []
        suppress_auth = False

        for _ in range(_MAX_REDIRECTS + 1):
            response = self._curl_get_scoped(url, suppress_auth=suppress_auth)
            if response.status_code not in _REDIRECT_STATUSES:
                response.history = history
                return response

            location = self._redirect_location(response)
            if not location:
                response.history = history
                return response

            history.append(response)
            if len(history) > _MAX_REDIRECTS:
                exceptions = self._curl_requests.exceptions
                error_cls = getattr(exceptions, "TooManyRedirects", exceptions.RequestException)
                raise error_cls(f"Exceeded {_MAX_REDIRECTS} redirects")

            next_url = urljoin(url, str(location))
            if not suppress_auth and _should_strip_auth(url, next_url):
                suppress_auth = True
            url = next_url

        exceptions = self._curl_requests.exceptions
        error_cls = getattr(exceptions, "TooManyRedirects", exceptions.RequestException)
        raise error_cls(f"Exceeded {_MAX_REDIRECTS} redirects")

    def _suppressed_auth_headers(self):
        headers = getattr(self.session, "headers", None)
        if headers is None:
            return None
        present = {str(key).lower() for key in headers}
        suppressed = {name: None for name in _AUTH_HEADERS if name.lower() in present}
        return suppressed or None

    def _curl_get_scoped(self, url, *, suppress_auth=False):
        self._refresh_cookie_jar()
        scoped = self._cookie_jar.for_url(url)
        temp_cookies = self._curl_requests.Cookies(scoped.to_http_cookiejar())

        request_kwargs = {"timeout": self.timeout, "allow_redirects": False}
        if suppress_auth:
            suppressed = self._suppressed_auth_headers()
            if suppressed:
                request_kwargs["headers"] = suppressed

        session = self.session
        original_cookies = session._cookies
        try:
            session._cookies = temp_cookies
            response = session.get(url, **request_kwargs)
            _mark_cookie_attributes_from_response(response, temp_cookies)
            temp_jar = read_session_cookie_jar(session)
        finally:
            session._cookies = original_cookies

        if temp_jar is not None:
            self._merge_cookie_changes(scoped, temp_jar)
            write_session_cookie_jar(session, self._cookie_jar)

        return response

    def _merge_cookie_changes(self, scoped, temp_jar):
        temp_keys = {_cookie_key(cookie) for cookie in temp_jar}
        for cookie in list(scoped):
            key = _cookie_key(cookie)
            if key in temp_keys:
                continue
            for current in list(self._cookie_jar):
                if _cookie_key(current) == key:
                    self._cookie_jar.remove(current)
                    break
        for cookie in temp_jar:
            self._cookie_jar.add(cookie)
