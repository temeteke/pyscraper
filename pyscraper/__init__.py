import importlib
import warnings
from importlib.metadata import PackageNotFoundError, version
from importlib.util import find_spec

from .constants import HEADERS as HEADERS
from .cookies import (
    Cookie as Cookie,
)
from .cookies import (
    CookieJar as CookieJar,
)
from .cookies import (
    CookieStore as CookieStore,
)
from .cookies import (
    ResponseCookie as ResponseCookie,
)
from .cookies import (
    mark_cookie_attributes as mark_cookie_attributes,
)
from .cookies import (
    parse_response_cookies as parse_response_cookies,
)
from .cookies import (
    sync_response_cookies as sync_response_cookies,
)
from .cookies.store import (
    UnsupportedCookieSessionError as UnsupportedCookieSessionError,
)
from .cookies.store import (
    apply_cookie_jar as apply_cookie_jar,
)
from .errors import ExceptionTranslator as ExceptionTranslator
from .errors import PyscraperError as PyscraperError
from .session import (
    SessionCookieMixin as SessionCookieMixin,
)
from .session import (
    adopt_cookie_policy as adopt_cookie_policy,
)
from .session import (
    adopt_exception_translator as adopt_exception_translator,
)
from .session import (
    create_curl_cffi_session as create_curl_cffi_session,
)
from .session import (
    create_requests_session as create_requests_session,
)
from .session import (
    read_session_cookie_jar as read_session_cookie_jar,
)
from .session import (
    transform_session_cookie_jar as transform_session_cookie_jar,
)
from .webfile import WebFile as WebFile
from .webfile import WebFileClientError as WebFileClientError
from .webfile import WebFileConnectionError as WebFileConnectionError
from .webfile import WebFileError as WebFileError
from .webfile import WebFileSeekError as WebFileSeekError
from .webfile import WebFileServerError as WebFileServerError
from .webpage import WebPageBrowserError as WebPageBrowserError
from .webpage import WebPageClickInterceptedError as WebPageClickInterceptedError
from .webpage import WebPageConnectionError as WebPageConnectionError
from .webpage import WebPageError as WebPageError
from .webpage import WebPageNoSuchElementError as WebPageNoSuchElementError
from .webpage import WebPageStaleElementReferenceError as WebPageStaleElementReferenceError
from .webpage import WebPageTimeoutError as WebPageTimeoutError

_DEPRECATED_EXPORTS = {
    "PyscraperRequestsSession": (
        ".session.requests",
        "Session",
        "PyscraperRequestsSession is deprecated; use pyscraper.session.requests.Session instead",
    ),
    "PyscraperCurlCffiSession": (
        ".session.curl_cffi",
        "Session",
        "PyscraperCurlCffiSession is deprecated; use pyscraper.session.curl_cffi.Session instead",
    ),
    "WebPageRequests": (
        ".webpage.requests",
        "WebPage",
        "WebPageRequests is deprecated; use pyscraper.webpage.requests.WebPage instead",
    ),
    "WebPageCurl": (
        ".webpage.curl",
        "WebPage",
        "WebPageCurl is deprecated; use pyscraper.webpage.curl.WebPage instead",
    ),
    "WebPageCurlCffi": (
        ".webpage.curl_cffi",
        "WebPage",
        "WebPageCurlCffi is deprecated; use pyscraper.webpage.curl_cffi.WebPage instead",
    ),
    "WebPageSeleniumChrome": (
        ".webpage.selenium.chrome",
        "WebPage",
        "WebPageSeleniumChrome is deprecated; use "
        "pyscraper.webpage.selenium.chrome.WebPage instead",
    ),
    "WebPageSeleniumFirefox": (
        ".webpage.selenium.firefox",
        "WebPage",
        "WebPageSeleniumFirefox is deprecated; use "
        "pyscraper.webpage.selenium.firefox.WebPage instead",
    ),
    "WebPagePlaywrightChromium": (
        ".webpage.playwright.chromium",
        "WebPage",
        "WebPagePlaywrightChromium is deprecated; use "
        "pyscraper.webpage.playwright.chromium.WebPage instead",
    ),
    "WebPagePlaywrightFirefox": (
        ".webpage.playwright.firefox",
        "WebPage",
        "WebPagePlaywrightFirefox is deprecated; use "
        "pyscraper.webpage.playwright.firefox.WebPage instead",
    ),
    "WebPagePlaywrightWebKit": (
        ".webpage.playwright.webkit",
        "WebPage",
        "WebPagePlaywrightWebKit is deprecated; use "
        "pyscraper.webpage.playwright.webkit.WebPage instead",
    ),
}

_LAZY_EXPORTS = {
    "CaptureSession": (".webpage.playwright", "CaptureSession"),
    "HlsFile": (".hlsfile", "HlsFile"),
    "HlsFileError": (".hlsfile", "HlsFileError"),
    "RequestEntry": (".webpage.playwright", "RequestEntry"),
}


def __getattr__(name):
    deprecated = _DEPRECATED_EXPORTS.get(name)
    if deprecated is not None:
        module_name, attr_name, message = deprecated
        module = importlib.import_module(module_name, __name__)
        value = getattr(module, attr_name)
        warnings.warn(message, DeprecationWarning, stacklevel=2)
        return value
    target = _LAZY_EXPORTS.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module_name, attr_name = target
    module = importlib.import_module(module_name, __name__)
    value = getattr(module, attr_name)
    globals()[name] = value
    return value


def __dir__():
    return sorted(set(globals()) | set(__all__))


try:
    __version__ = version("pyscraper")
except PackageNotFoundError:
    __version__ = "unknown"

_CORE_EXPORTS = [
    "Cookie",
    "CookieJar",
    "CookieStore",
    "ResponseCookie",
    "UnsupportedCookieSessionError",
    "ExceptionTranslator",
    "adopt_exception_translator",
    "apply_cookie_jar",
    "read_session_cookie_jar",
    "transform_session_cookie_jar",
    "mark_cookie_attributes",
    "parse_response_cookies",
    "SessionCookieMixin",
    "adopt_cookie_policy",
    "sync_response_cookies",
    "create_requests_session",
    "create_curl_cffi_session",
    "WebPageError",
    "WebPageTimeoutError",
    "WebPageNoSuchElementError",
    "WebPageClickInterceptedError",
    "WebPageStaleElementReferenceError",
    "WebPageBrowserError",
    "WebPageConnectionError",
    "PyscraperError",
    "WebFile",
    "WebFileError",
    "WebFileConnectionError",
    "WebFileClientError",
    "WebFileServerError",
    "WebFileSeekError",
    "HEADERS",
    "__version__",
]

_OPTIONAL_EXPORTS = (
    (
        "playwright",
        ("playwright",),
        ("CaptureSession", "RequestEntry"),
    ),
    ("hls", ("m3u8", "ffmpy"), ("HlsFile", "HlsFileError")),
)


def _optional_available(module_name):
    try:
        return find_spec(module_name) is not None
    except (ImportError, AttributeError, ValueError):
        return False


__all__ = _CORE_EXPORTS + [
    name
    for _extra, modules, names in _OPTIONAL_EXPORTS
    if all(_optional_available(module) for module in modules)
    for name in names
]
