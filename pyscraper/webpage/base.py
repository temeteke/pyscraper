import logging
import os
import re
from abc import ABC, abstractmethod
from datetime import datetime
from functools import lru_cache
from html import escape as _escape_html
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse

import lxml.html
from retry import retry

from pyscraper.errors import PyscraperError
from pyscraper.utils import URLComparisonMixin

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


def _get_env_anycase(name):
    """Read environment variable with lowercase priority (Selenium convention).

    Selenium's ClientConfig.get_proxy_url reads lowercase first:

        os.environ.get("no_proxy", os.environ.get("NO_PROXY"))

    This helper applies the same convention to all proxy-related env vars.

    Args:
        name: Uppercase variable name (e.g. "HTTP_PROXY", "NO_PROXY")

    Returns:
        Value of the lowercase variant if set, otherwise uppercase, or None.
    """
    lower = name.lower()
    return os.environ.get(lower) or os.environ.get(name)


def merge_url_params(url, params: dict | None = None, encoding=None):
    """Merge additional query params into a URL.

    Existing query strings are preserved and ``params`` values overwrite
    same-named keys. Returns ``url`` unchanged when ``params`` is falsy.
    """
    if not params:
        return url
    parsed_url = urlparse(url)
    parsed_qs = parse_qs(parsed_url.query, keep_blank_values=True)
    parsed_qs.update(params)
    return urlunparse(
        parsed_url._replace(query=urlencode(parsed_qs, doseq=True, encoding=encoding))
    )


def configure_no_proxy_for_remote(remote_url):
    """Add a remote browser URL's host to ``no_proxy``/``NO_PROXY``."""
    parsed = urlparse(remote_url)
    host = parsed.hostname
    if not host:
        return
    netloc = f"[{host}]" if ":" in host else host
    if parsed.port is not None:
        netloc = f"{netloc}:{parsed.port}"

    tokens = []
    for key in ("no_proxy", "NO_PROXY"):
        current = os.environ.get(key)
        if not current:
            continue
        for token in current.split(","):
            token = token.strip()
            if token and token not in tokens:
                tokens.append(token)
    if netloc not in tokens:
        tokens.append(netloc)
    merged = ",".join(tokens)
    os.environ["no_proxy"] = merged
    os.environ["NO_PROXY"] = merged


def dump_html(html, file_stem=None):
    """Write ``html`` to ``<file_stem>.html`` and return its path."""
    if not file_stem:
        file_stem = datetime.now().strftime("%Y%m%d_%H%M%S")

    file_path = Path(file_stem + ".html")
    with file_path.open("w", encoding="utf-8") as f:
        f.write(html)

    return file_path


def capture_scroll_screenshots(stem_path, scroll_height, viewport_height, scroll_to, screenshot):
    """Scroll through a page and return paths of the saved screenshots."""
    files = []
    for scroll in iter_scroll_positions(scroll_height, viewport_height):
        scroll_to(scroll)
        png_path = Path(f"{stem_path}_{scroll}.png")
        screenshot(str(png_path))
        files.append(png_path)
    return files


def dump_with_scroll_screenshots(
    html,
    file_stem,
    scroll_height,
    viewport_height,
    scroll_to,
    screenshot,
):
    """Write HTML, then capture viewport screenshots down the page."""
    file_path = dump_html(html, file_stem)
    files = [file_path]
    stem_path = file_path.with_suffix("")
    files.extend(
        capture_scroll_screenshots(
            stem_path, scroll_height, viewport_height, scroll_to, screenshot
        )
    )
    return files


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


def iter_scroll_positions(scroll_height, viewport_height):
    """Yield scroll offsets covering ``scroll_height``.

    A non-positive viewport falls back to a single capture at offset 0
    so callers never loop forever when the viewport size is unavailable.
    """
    if scroll_height is None or scroll_height <= 0:
        return
    step = viewport_height if viewport_height and viewport_height > 0 else scroll_height
    scroll = 0
    while scroll < scroll_height:
        yield scroll
        scroll += step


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
        return [dump_html(self.html, file_stem)]


class WebPage(URLComparisonMixin, WebPageParserMixin):
    def __init__(self, url, params: dict | None = None, encoding=None):
        self.encoding = encoding
        if not params:
            self.request_url = url
            return

        self.request_url = merge_url_params(url, params, encoding=encoding)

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
