import requests

from pyscraper.cookies.http_headers import _mark_cookie_attributes_from_response
from pyscraper.requests import RequestsMixin
from pyscraper.webpage import (
    WebPage,
    WebPageConnectionError,
    WebPageError,
    WebPageTimeoutError,
)
from pyscraper.webpage_http import WebPageHTTPMixin


class WebPageRequests(WebPageHTTPMixin, RequestsMixin, WebPage):
    def _request_page(self):
        return self.session.get(self.request_url, timeout=self.timeout)

    def _translate_request_exception(self, exc):
        if isinstance(exc, requests.exceptions.ConnectionError):
            return WebPageConnectionError(exc)
        if isinstance(exc, requests.exceptions.Timeout):
            return WebPageTimeoutError(exc)
        if isinstance(exc, requests.exceptions.RequestException):
            return WebPageError(exc)
        return None

    def _after_response(self, response):
        _mark_cookie_attributes_from_response(response, self.session.cookies)
