import codecs
import logging
import re
from collections.abc import Mapping
from contextvars import ContextVar
from functools import lru_cache
from html.parser import HTMLParser

from pyscraper.cookies.model import CookieInput
from pyscraper.errors import ExceptionTranslator
from pyscraper.webpage.errors import (
    WebPageClientError,
    WebPageError,
    WebPageResponseError,
    WebPageServerError,
)

logger = logging.getLogger(__name__)

_SUPPRESS_AUTO_RAISE_FOR_STATUS = ContextVar(
    "pyscraper_webpage_suppress_auto_raise_for_status", default=False
)

_XML_ENCODING_RE = re.compile(
    rb"^\s*<\?xml\b[^>]*?\bencoding\s*=\s*[\"']([^\"']+)[\"']",
    re.IGNORECASE,
)


_UNUSABLE_WEB_ENCODINGS = frozenset({"idna", "punycode", "unicode-escape", "raw-unicode-escape"})
_BOM_PREFIXES = {
    "utf-8": codecs.BOM_UTF8,
    "utf-16-le": codecs.BOM_UTF16_LE,
    "utf-16-be": codecs.BOM_UTF16_BE,
    "utf-32-le": codecs.BOM_UTF32_LE,
    "utf-32-be": codecs.BOM_UTF32_BE,
}


@lru_cache(maxsize=128)
def _normalize_encoding_name(value):
    try:
        info = codecs.lookup(value)
    except LookupError:
        return None
    if not getattr(info, "_is_text_encoding", True):
        return None
    canonical = info.name
    if canonical == "utf-8-sig":
        canonical = "utf-8"
    candidate = canonical.replace("_", "-")
    if candidate in _UNUSABLE_WEB_ENCODINGS:
        return None
    try:
        b"\xff\x80".decode(candidate, errors="replace")
        "café".encode(candidate, errors="replace")
    except (LookupError, UnicodeError, ValueError, TypeError):
        return None
    return candidate


def _usable_encoding(value):
    if not isinstance(value, str) or not value.strip():
        return None
    return _normalize_encoding_name(value.strip())


def _charset_from_content_type(value):
    if not isinstance(value, str):
        return None
    parts = value.split(";")
    for part in parts[1:]:
        name, separator, raw_value = part.partition("=")
        if separator and name.strip().lower() == "charset":
            charset = raw_value.strip().strip("\"'")
            if charset:
                return _usable_encoding(charset.split()[0])
    return None


def _content_type_from_headers(headers):
    if not isinstance(headers, Mapping):
        return None
    for key, value in headers.items():
        if str(key).lower() == "content-type" and isinstance(value, str):
            return value
    return None


def _charset_from_headers(headers):
    return _charset_from_content_type(_content_type_from_headers(headers))


def _bom_encoding(content):
    if not isinstance(content, (bytes, bytearray)) or not content:
        return None
    content = bytes(content)
    if content.startswith(codecs.BOM_UTF8):
        return "utf-8"
    if content.startswith((codecs.BOM_UTF32_LE, codecs.BOM_UTF32_BE)):
        return "utf-32"
    if content.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return "utf-16"
    return None


class _MetaCharsetParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.encoding = None

    def _handle_meta(self, attrs):
        if self.encoding is not None:
            return
        attr_map = {name.lower(): (value or "") for name, value in attrs}
        if "charset" in attr_map:
            self.encoding = _usable_encoding(attr_map["charset"].strip())
        elif attr_map.get("http-equiv", "").strip().lower() == "content-type":
            self.encoding = _charset_from_content_type(attr_map.get("content", ""))

    def handle_starttag(self, tag, attrs):
        if tag.lower() == "meta":
            self._handle_meta(attrs)

    def handle_startendtag(self, tag, attrs):
        if tag.lower() == "meta":
            self._handle_meta(attrs)


def _charset_from_document(content):
    if not isinstance(content, (bytes, bytearray)) or not content:
        return None
    data = bytes(content)
    match = _XML_ENCODING_RE.match(data[:4096])
    if match:
        try:
            encoding = _usable_encoding(match.group(1).decode("ascii"))
        except UnicodeDecodeError:
            encoding = None
        if encoding:
            return encoding
    parser = _MetaCharsetParser()
    try:
        parser.feed(data[:65536].decode("latin-1"))
        parser.close()
    except Exception:
        return parser.encoding
    return parser.encoding


def _decode_html(content, encoding):
    try:
        info = codecs.lookup(encoding)
        decode_encoding = encoding
    except LookupError:
        info = codecs.lookup("utf-8")
        decode_encoding = "utf-8"
    bom = _BOM_PREFIXES.get(info.name)
    if bom is not None and content.startswith(bom):
        content = content[len(bom) :]
    try:
        return content.decode(decode_encoding, errors="replace")
    except (LookupError, UnicodeError):
        return content.decode("utf-8", errors="replace")


def _response_url(response):
    url = getattr(response, "url", None)
    return url if isinstance(url, str) else None


def _response_status_error(response):
    status_code = getattr(response, "status_code", None)
    url = _response_url(response)
    if status_code is not None and 400 <= status_code < 500:
        return WebPageClientError(f"HTTP {status_code}", status_code=status_code, url=url)
    if status_code is not None and 500 <= status_code < 600:
        return WebPageServerError(f"HTTP {status_code}", status_code=status_code, url=url)
    return None


def _response_exists(response):
    """Map an HTTP response to the ``exists()`` contract.

    Any HTTP response with a status below 400 is reachable; 4xx and 5xx
    responses are not. Transport failures propagate separately.
    """
    return response.status_code < 400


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
        exception_translator: ExceptionTranslator | None = None,
        raise_for_status: bool = False,
    ):
        self.response = None

        super().__init__(url, params=params, encoding=encoding)

        self.request_headers = dict(headers) if headers else {}
        self._init_cookies(cookies)
        self.session = session
        self.timeout = timeout
        self.exception_translator = exception_translator
        self._raise_for_status = raise_for_status
        self._resolved_encoding_cache = None

    @property
    def url(self):
        if self.response is None:
            return self.request_url
        else:
            return self.response.url

    @url.setter
    def url(self, url):
        if self.response is not None:
            raise WebPageError("Cannot change url while the page is open; close it first")
        self.request_url = url

    def _resolve_encoding(self, response):
        if encoding := _usable_encoding(getattr(self, "request_encoding", None)):
            return encoding
        if response is None:
            return "utf-8"
        content = getattr(response, "content", None)
        if encoding := _bom_encoding(content):
            return encoding
        if encoding := _charset_from_headers(getattr(response, "headers", None)):
            return encoding
        if encoding := _charset_from_document(content):
            return encoding
        if isinstance(content, (bytes, bytearray)):
            try:
                apparent = getattr(response, "apparent_encoding", None)
            except (TypeError, ValueError, LookupError):
                apparent = None
            if encoding := _usable_encoding(apparent):
                return encoding
        if encoding := _usable_encoding(getattr(response, "encoding", None)):
            return encoding
        return "utf-8"

    @property
    def encoding(self):
        response = self.response
        content = getattr(response, "content", None) if response is not None else None
        try:
            response_encoding = (
                getattr(response, "encoding", None) if response is not None else None
            )
        except Exception:
            response_encoding = None
        cacheable = not isinstance(content, bytearray)
        key = (
            response,
            response_encoding,
            _content_type_from_headers(getattr(response, "headers", None))
            if response is not None
            else None,
            id(content),
            len(content) if isinstance(content, (bytes, bytearray, str)) else None,
        )
        cache = getattr(self, "_resolved_encoding_cache", None) if cacheable else None
        if cache is not None:
            cached_key, cached_encoding = cache
            if cached_key[0] is response and cached_key[1:] == key[1:]:
                return cached_encoding
        encoding = self._resolve_encoding(response)
        self._resolved_encoding_cache = (key, encoding) if cacheable else None
        return encoding

    @encoding.setter
    def encoding(self, value):
        self.request_encoding = value
        self._resolved_encoding_cache = None
        if self.response is not None:
            self.response.encoding = value

    @property
    def html(self):
        if self.response is None:
            raise WebPageError("Response is not opened yet")

        content = getattr(self.response, "content", None)
        if isinstance(content, (bytes, bytearray)):
            if not content:
                return ""
            return _decode_html(bytes(content), self.encoding)
        if isinstance(content, str):
            return content
        return self.response.text

    @property
    def lxml_html(self):
        if self.response is None:
            raise WebPageError("Response is not opened yet")

        return super().lxml_html

    def _request_page(self):
        raise NotImplementedError

    def _translate_request_exception(self, exc):
        return None

    def _after_response(self, response):
        pass

    def raise_for_status(self):
        """Raise a response-status exception for 4xx/5xx responses.

        Does nothing for 2xx/3xx responses and leaves the response open.
        """
        if self.response is None:
            raise WebPageError("Response is not opened yet")
        error = _response_status_error(self.response)
        if error is not None:
            raise error

    def open_response(self):
        logger.debug("Getting {}".format(self.request_url))
        logger.debug("Request Headers: " + str(self.session.headers))

        # Order matters: ConnectionError/Timeout subclass RequestException.
        # Status errors are optional here: when raise_for_status is enabled
        # they are raised after the response has been fully prepared.
        try:
            self.response = self._request_page()
        except Exception as exc:
            translated = self._translate_request_exception(exc)
            if self.exception_translator is not None:
                custom = self.exception_translator(exc, translated)
                if custom is not None:
                    translated = custom
            if translated is None or translated is exc:
                raise
            raise translated from exc

        try:
            logger.debug("Response Headers: " + str(self.response.headers))
            self._after_response(self.response)
            self._resolved_encoding_cache = None

            if encoding := getattr(self, "request_encoding", None):
                self.response.encoding = encoding
            if self._raise_for_status and not _SUPPRESS_AUTO_RAISE_FOR_STATUS.get():
                try:
                    self.raise_for_status()
                except WebPageResponseError as error:
                    if self.exception_translator is not None:
                        custom = self.exception_translator(error, error)
                        if custom is not None and custom is not error:
                            raise custom from error
                    raise
        except BaseException:
            try:
                self.close_response()
            except Exception:
                logger.debug("Failed to close response after open failure", exc_info=True)
            raise

    def close_response(self):
        if self.response is not None:
            self._resolved_encoding_cache = None
            try:
                self.response.close()
            finally:
                self.response = None

    def open(self):
        if self.response is not None:
            self.close_response()
        try:
            self.open_session()
            self.open_response()
        except Exception:
            self._abort_open_session()
            raise
        return self

    def close(self):
        try:
            self.close_response()
        finally:
            self.close_session()

    def exists(self):
        """Check reachability with a GET request.

        Returns True for 2xx/3xx and False for 4xx/5xx responses;
        connection and timeout failures propagate. An already-open page
        is inspected without refetching and is left open. Automatic status
        checking and status translator mapping are bypassed for this check.
        This is a reachability check only, not a validity check (same
        contract as :meth:`WebFile.exists() <pyscraper.webfile.WebFile.exists>`).
        """
        if self.response is None:
            token = _SUPPRESS_AUTO_RAISE_FOR_STATUS.set(True)
            try:
                with self as page:
                    return _response_exists(page.response)
            finally:
                _SUPPRESS_AUTO_RAISE_FOR_STATUS.reset(token)

        return _response_exists(self.response)
