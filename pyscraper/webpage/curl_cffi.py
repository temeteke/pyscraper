import logging

from pyscraper.cookies.http_headers import sync_response_cookies
from pyscraper.errors import ExceptionTranslator
from pyscraper.session.curl_cffi import Session as CurlCffiSession
from pyscraper.session.lifecycle import HTTPSessionLifecycleMixin
from pyscraper.webpage.base import (
    WebPage as BaseWebPage,
)
from pyscraper.webpage.errors import (
    WebPageConnectionError,
    WebPageConnectTimeoutError,
    WebPageProxyError,
    WebPageReadTimeoutError,
    WebPageRedirectError,
    WebPageRequestError,
    WebPageRequestTimeoutError,
    WebPageSSLError,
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
        raise_for_status: bool = False,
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
            raise_for_status=raise_for_status,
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

        def matches(*names):
            for name in names:
                exception_class = getattr(exceptions, name, None)
                if exception_class is not None and isinstance(exc, exception_class):
                    return True
            return False

        if matches("ConnectTimeout"):
            return WebPageConnectTimeoutError(exc)
        if matches("SSLError", "CertificateVerifyError"):
            return WebPageSSLError(exc)
        if matches("ProxyError"):
            return WebPageProxyError(exc)
        if matches("ReadTimeout"):
            return WebPageReadTimeoutError(exc)
        if matches("Timeout"):
            return WebPageRequestTimeoutError(exc)
        if matches("TooManyRedirects"):
            return WebPageRedirectError(exc)
        if matches("ConnectionError", "DNSError"):
            return WebPageConnectionError(exc)
        if matches("CurlError", "RequestException"):
            return WebPageRequestError(exc)
        return None

    def _after_response(self, response):
        sync_response_cookies(self.session, response)
        self._refresh_cookie_jar()


WebPageCurlCffi = WebPage
__all__ = ["WebPage", "WebPageCurlCffi"]
