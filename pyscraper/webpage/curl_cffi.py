import logging

from pyscraper._deprecation import warn_deprecated
from pyscraper.cookies.http_headers import sync_response_cookies
from pyscraper.errors import ExceptionTranslator
from pyscraper.session.curl_cffi import Session as CurlCffiSession
from pyscraper.session.lifecycle import HTTPSessionLifecycleMixin
from pyscraper.webpage.base import (
    WebPage as BaseWebPage,
)
from pyscraper.webpage.base import (
    WebPageConnectionError,
    WebPageError,
)
from pyscraper.webpage.http import WebPageHTTPMixin

logger = logging.getLogger(__name__)

_CURL_CFFI_INSTALL_HINT = (
    "curl_cffi support requires the optional 'curl-cffi' extra. "
    'Install it with: pip install "pyscraper[curl-cffi]"'
)

try:
    import curl_cffi.requests
except ImportError as exc:
    if (exc.name or "").split(".")[0] != "curl_cffi":
        raise
    raise ImportError(_CURL_CFFI_INSTALL_HINT) from exc


class WebPage(WebPageHTTPMixin, HTTPSessionLifecycleMixin, BaseWebPage):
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
        exception_translator: ExceptionTranslator | None = None,
    ):
        if session is not None and impersonate is not None:
            raise ValueError("session and impersonate cannot be used together")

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

    @property
    def encoding(self):
        return WebPageHTTPMixin.encoding.fget(self)

    @encoding.setter
    def encoding(self, value):
        self.request_encoding = value
        self._resolved_encoding_cache = None
        if self.response is None:
            return
        self.response.__dict__.pop("_text", None)
        if value is None:
            self.response.__dict__.pop("_encoding", None)
        else:
            self.response.encoding = value

    def _create_session(self):
        kwargs = {}
        if self.impersonate is not None:
            kwargs["impersonate"] = self.impersonate
        return CurlCffiSession(**kwargs)

    def _should_inject_default_user_agent(self):
        return not self.impersonate and not getattr(
            getattr(self, "session", None), "impersonate", None
        )

    def _request_page(self):
        return self.session.get(self.request_url, timeout=self.timeout)

    def _translate_request_exception(self, exc):
        exceptions = curl_cffi.requests.exceptions
        if isinstance(exc, (exceptions.ConnectionError, exceptions.Timeout)):
            return WebPageConnectionError(exc)
        proxy_error = getattr(exceptions, "ProxyError", None)
        if proxy_error is not None and isinstance(exc, proxy_error):
            return WebPageConnectionError(exc)
        curl_error = getattr(exceptions, "CurlError", None)
        if curl_error is not None and isinstance(exc, curl_error):
            return WebPageError(exc)
        if isinstance(exc, exceptions.RequestException):
            return WebPageError(exc)
        return None

    def _after_response(self, response):
        sync_response_cookies(self.session, response)
        self._refresh_cookie_jar()


def __getattr__(name):
    if name == "WebPageCurlCffi":
        warn_deprecated(
            "pyscraper.webpage.curl_cffi.WebPageCurlCffi", "pyscraper.webpage.curl_cffi.WebPage"
        )
        return WebPage
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = ["WebPage"]
