import requests

from pyscraper.cookies.http_headers import mark_cookie_attributes
from pyscraper.session.requests import RequestsMixin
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


class WebPage(WebPageHTTPMixin, RequestsMixin, BaseWebPage):
    def _request_page(self):
        return self.session.get(self.request_url, timeout=self.timeout)

    def _translate_request_exception(self, exc):
        exceptions = requests.exceptions
        if isinstance(exc, exceptions.ConnectTimeout):
            return WebPageConnectTimeoutError(exc)
        if isinstance(exc, exceptions.SSLError):
            return WebPageSSLError(exc)
        if isinstance(exc, exceptions.ProxyError):
            return WebPageProxyError(exc)
        if isinstance(exc, exceptions.ReadTimeout):
            return WebPageReadTimeoutError(exc)
        if isinstance(exc, exceptions.Timeout):
            return WebPageRequestTimeoutError(exc)
        if isinstance(exc, exceptions.TooManyRedirects):
            return WebPageRedirectError(exc)
        if isinstance(exc, exceptions.ConnectionError):
            return WebPageConnectionError(exc)
        if isinstance(exc, exceptions.RequestException):
            return WebPageRequestError(exc)
        return None

    def _after_response(self, response):
        mark_cookie_attributes(response, self.session.cookies)


WebPageRequests = WebPage
__all__ = ["WebPage", "WebPageRequests"]
