import requests

from pyscraper.cookies.http_headers import mark_cookie_attributes
from pyscraper.session.requests import RequestsMixin
from pyscraper.webpage.base import (
    WebPage as BaseWebPage,
)
from pyscraper.webpage.base import (
    WebPageConnectionError,
    WebPageError,
)
from pyscraper.webpage.http import WebPageHTTPMixin


class WebPage(WebPageHTTPMixin, RequestsMixin, BaseWebPage):
    def _request_page(self):
        return self.session.get(self.request_url, timeout=self.timeout)

    def _translate_request_exception(self, exc):
        if isinstance(exc, (requests.exceptions.ConnectionError, requests.exceptions.Timeout)):
            return WebPageConnectionError(exc)
        if isinstance(exc, requests.exceptions.RequestException):
            return WebPageError(exc)
        return None

    def _after_response(self, response):
        mark_cookie_attributes(response, self.session.cookies)


WebPageRequests = WebPage
__all__ = ["WebPage", "WebPageRequests"]
