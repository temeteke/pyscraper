import logging

import lxml.html

from pyscraper.cookies.model import CookieInput
from pyscraper.webpage.base import WebPageError

logger = logging.getLogger(__name__)


def _response_exists(response):
    """Map an HTTP response to the ``exists()`` contract.

    A 4xx response is treated as "not reachable" (``False``). A 5xx
    response is inconclusive, so it propagates as a ``WebPageError``
    carrying its ``status_code`` instead of being reported as absent.
    """
    status_code = response.status_code
    if status_code < 400:
        return True
    if status_code < 500:
        return False
    raise WebPageError(f"HTTP {status_code}", status_code=status_code)


class WebPageHTTPMixin:
    """Shared HTTP page lifecycle mixin for HTTP backends."""

    def __init__(
        self,
        url,
        params: dict | None = None,
        encoding=None,
        headers: dict | None = None,
        cookies: CookieInput = None,
        session=None,
        timeout=10,
        exception_translator=None,
    ):
        self.response = None

        super().__init__(url, params=params, encoding=encoding)

        self.request_headers = dict(headers) if headers else {}
        self._init_cookies(cookies)
        self.session = session
        self.timeout = timeout
        self.exception_translator = exception_translator

    @property
    def url(self):
        if self.response is None:
            return self.request_url
        else:
            return self.response.url

    @url.setter
    def url(self, url):
        self.request_url = url

        if self.response is not None:
            self.close_response()
            self.open_response()

    @property
    def encoding(self):
        if self.response is None:
            return self.request_encoding
        else:
            return self.response.encoding

    @encoding.setter
    def encoding(self, value):
        self.request_encoding = value

        if self.response is not None:
            self.close_response()
            self.open_response()

    @property
    def html(self):
        if self.response is None:
            raise WebPageError("Response is not opened yet")

        return self.response.text

    @property
    def lxml_html(self):
        if self.response is None:
            raise WebPageError("Response is not opened yet")

        if not self.request_encoding:
            if html := self.response.content:
                return lxml.html.fromstring(html)

        return super().lxml_html

    def _request_page(self):
        raise NotImplementedError

    def _translate_request_exception(self, exc):
        return None

    def _after_response(self, response):
        pass

    def open_response(self):
        logger.debug("Getting {}".format(self.request_url))
        logger.debug("Request Headers: " + str(self.session.headers))

        # Order matters: ConnectionError/Timeout subclass RequestException.
        # Status errors are intentionally not raised here (no raise_for_status):
        # a non-2xx response is still a successful fetch at this layer.
        try:
            self.response = self._request_page()
        except Exception as exc:
            translated = self._translate_request_exception(exc)
            if self.exception_translator is not None:
                custom = self.exception_translator(exc, translated)
                if custom is not None:
                    translated = custom
            if translated is None:
                raise
            raise translated from exc

        logger.debug("Response Headers: " + str(self.response.headers))
        self._after_response(self.response)

        if encoding := getattr(self, "request_encoding", None):
            self.response.encoding = encoding

    def close_response(self):
        if self.response is not None:
            self.response.close()
            self.response = None

    def open(self):
        try:
            self.open_session()
            self.open_response()
        except Exception:
            self._abort_open_session()
            raise
        return self

    def close(self):
        self.close_response()
        self.close_session()

    def exists(self):
        """Check reachability with a GET request.

        Returns False for 4xx client errors and raises
        :class:`WebPageError` (with ``status_code``) for 5xx responses;
        connection and timeout failures propagate. An already-open page
        is inspected without refetching and is left open. This is a
        reachability check only, not a validity check (same contract as
        :meth:`WebFile.exists() <pyscraper.webfile.WebFile.exists>`).
        """
        if self.response is None:
            with self as page:
                return _response_exists(page.response)

        return _response_exists(self.response)
