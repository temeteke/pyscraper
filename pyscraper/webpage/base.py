import importlib
import logging
import re
from abc import ABC, abstractmethod
from functools import lru_cache
from html import escape as _escape_html

import lxml.html
from retry import retry

from pyscraper._deprecation import warn_deprecated
from pyscraper.errors import PyscraperError
from pyscraper.utils import URLComparisonMixin
from pyscraper.webpage.helpers import dump_html as _dump_html
from pyscraper.webpage.helpers import merge_url_params as _merge_url_params

logger = logging.getLogger(__name__)

_XML_DECLARATION_RE = re.compile(r"^\s*<\?xml\s+[^>]*\?>", re.IGNORECASE)


def _parse_html(html):
    if not html:
        return None
    html = html.lstrip("\ufeff")
    html = _XML_DECLARATION_RE.sub("", html, count=1)
    if not html.strip():
        return None
    return lxml.html.fromstring(html)


@lru_cache(maxsize=128)
def _lxml_output_encoding(encoding):
    if not encoding:
        return "utf-8"
    try:
        result = lxml.html.tostring(
            lxml.html.fromstring("<p></p>"), method="html", encoding=encoding
        )
    except (LookupError, ValueError, TypeError, AttributeError):
        return "utf-8"
    if not isinstance(result, bytes):
        return "utf-8"
    return encoding


def _serialize_outer_html(element, encoding):
    output_encoding = _lxml_output_encoding(encoding)
    return (
        lxml.html.tostring(element, method="html", encoding=output_encoding, with_tail=False)
        .decode(encoding=output_encoding)
        .strip()
    )


def _serialize_inner_html(element, encoding):
    output_encoding = _lxml_output_encoding(encoding)
    parts = []
    if element.text:
        parts.append(_escape_html(element.text, quote=False))
    for child in element:
        parts.append(
            lxml.html.tostring(child, encoding=output_encoding).decode(encoding=output_encoding)
        )
    return "".join(parts).strip()


class WebPageError(PyscraperError):
    """Base class for WebPage failures.

    ``status_code`` defaults to None: browser interaction failures do not
    originate from an HTTP response.
    """


class WebPageTimeoutError(WebPageError):
    """A browser wait for an element or a clickable state timed out."""


class WebPageNoSuchElementError(WebPageError):
    """An element referenced by XPath could not be found."""


class WebPageClickInterceptedError(WebPageError):
    """A click was intercepted by another element (e.g. an overlay)."""


class WebPageStaleElementReferenceError(WebPageError):
    """A referenced element is no longer attached to the DOM."""


class WebPageBrowserError(WebPageError):
    """Any other browser automation failure, wrapped with its cause."""


class WebPageConnectionError(WebPageError):
    """A connection-level failure while fetching a page, including timeouts.

    ``status_code`` is None: no HTTP response was received. The original
    exception (for example a request timeout) is preserved as ``__cause__``.
    """


class WebPageElement:
    def __init__(self, element, encoding=None):
        self.lxml_html = element
        if encoding:
            self.encoding = encoding
        else:
            self.encoding = "utf-8"

    @property
    def html(self):
        return _serialize_outer_html(self.lxml_html, self.encoding)

    @property
    def inner_html(self):
        return _serialize_inner_html(self.lxml_html, self.encoding)

    @property
    def text(self):
        return self.lxml_html.text

    @property
    def inner_text(self):
        return "".join(self.lxml_html.itertext()).strip()

    @property
    def attributes(self):
        return self.lxml_html.attrib

    def get(self, xpath):
        return [WebPageElement(element, self.encoding) for element in self.lxml_html.xpath(xpath)]

    def xpath(self, xpath):
        return self.lxml_html.xpath(xpath)

    def itertext(self):
        return self.lxml_html.itertext()


class WebPageParserMixin(ABC):
    @property
    @abstractmethod
    def html(self):
        pass

    @property
    def encoding(self):
        if encoding := getattr(self, "request_encoding", None):
            return encoding
        else:
            return "utf-8"

    @encoding.setter
    def encoding(self, value):
        self.request_encoding = value

    @property
    def lxml_html(self):
        return _parse_html(self.html)

    def get(self, xpath):
        return [WebPageElement(element, encoding=self.encoding) for element in self.xpath(xpath)]

    def get_html(self, xpath):
        root = self.lxml_html
        if root is None:
            return []

        return [_serialize_outer_html(x, self.encoding) for x in root.xpath(xpath)]

    def get_innerhtml(self, xpath):
        root = self.lxml_html
        if root is None:
            return []

        return [_serialize_inner_html(x, self.encoding) for x in root.xpath(xpath)]

    @retry(WebPageNoSuchElementError, tries=10, delay=1, logger=logger)
    def get_with_retry(self, xpath):
        results = self.get(xpath)
        if results:
            return results
        else:
            raise WebPageNoSuchElementError

    def xpath(self, xpath):
        root = self.lxml_html
        if root is None:
            return []

        return root.xpath(xpath)

    def dump(self, file_stem=None):
        """Write HTML to disk and return ``[html_path]``."""
        return [_dump_html(self.html, file_stem)]


class WebPage(URLComparisonMixin, WebPageParserMixin):
    def __init__(self, url, params: dict | None = None, encoding=None):
        self.encoding = encoding
        if not params:
            self.request_url = url
            return

        self.request_url = _merge_url_params(url, params, encoding=encoding)

    @property
    def url(self):
        return self.request_url

    @url.setter
    def url(self, value):
        self.request_url = value

    def __enter__(self):
        self.open()
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()

    def open(self):
        pass

    def close(self):
        pass


_DEPRECATED_HELPERS = {
    "_get_env_anycase",
    "merge_url_params",
    "configure_no_proxy_for_remote",
    "dump_html",
    "capture_scroll_screenshots",
    "dump_with_scroll_screenshots",
    "iter_scroll_positions",
}


def __getattr__(name):
    if name in _DEPRECATED_HELPERS:
        warn_deprecated(
            f"pyscraper.webpage.base.{name}",
            f"pyscraper.webpage.helpers.{name}",
        )
        helpers = importlib.import_module("pyscraper.webpage.helpers")
        return getattr(helpers, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
