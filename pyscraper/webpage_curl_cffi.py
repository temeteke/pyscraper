import importlib
import logging

from pyscraper.cookies.http_headers import sync_response_cookies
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


def _load_curl_cffi_requests():
    try:
        return importlib.import_module("curl_cffi.requests")
    except ImportError as exc:
        raise ImportError(_CURL_CFFI_INSTALL_HINT) from exc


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
        exception_translator=None,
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
            exception_translator=exception_translator,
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

    def _request_page(self):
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
        sync_response_cookies(self.session, response)
        self._refresh_cookie_jar()
