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
    ExceptionTranslatedSession as ExceptionTranslatedSession,
)
from .session import (
    adopt_cookie_policy as adopt_cookie_policy,
)
from .session import (
    adopt_exception_translator as adopt_exception_translator,
)
from .session import (
    compose_exception_translators as compose_exception_translators,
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
from .webfile import WebFileConnectTimeoutError as WebFileConnectTimeoutError
from .webfile import WebFileError as WebFileError
from .webfile import WebFileProxyError as WebFileProxyError
from .webfile import WebFileReadTimeoutError as WebFileReadTimeoutError
from .webfile import WebFileRedirectError as WebFileRedirectError
from .webfile import WebFileRequestError as WebFileRequestError
from .webfile import WebFileRequestTimeoutError as WebFileRequestTimeoutError
from .webfile import WebFileResponseError as WebFileResponseError
from .webfile import WebFileSeekError as WebFileSeekError
from .webfile import WebFileServerError as WebFileServerError
from .webfile import WebFileSSLError as WebFileSSLError
from .webpage import WebPageBrowserError as WebPageBrowserError
from .webpage import WebPageClickInterceptedError as WebPageClickInterceptedError
from .webpage import WebPageClientError as WebPageClientError
from .webpage import WebPageConnectionError as WebPageConnectionError
from .webpage import WebPageConnectTimeoutError as WebPageConnectTimeoutError
from .webpage import WebPageError as WebPageError
from .webpage import WebPageNoSuchElementError as WebPageNoSuchElementError
from .webpage import WebPageProxyError as WebPageProxyError
from .webpage import WebPageReadTimeoutError as WebPageReadTimeoutError
from .webpage import WebPageRedirectError as WebPageRedirectError
from .webpage import WebPageRequestError as WebPageRequestError
from .webpage import WebPageRequestTimeoutError as WebPageRequestTimeoutError
from .webpage import WebPageResponseError as WebPageResponseError
from .webpage import WebPageServerError as WebPageServerError
from .webpage import WebPageSSLError as WebPageSSLError
from .webpage import WebPageStaleElementReferenceError as WebPageStaleElementReferenceError
from .webpage import WebPageTimeoutError as WebPageTimeoutError
from .webpage.curl import WebPageCurl as WebPageCurl
from .webpage.requests import WebPageRequests as WebPageRequests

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
    "CaptureSession": (
        ".webpage.playwright.base",
        "CaptureSession",
        "CaptureSession is deprecated; use pyscraper.webpage.playwright.base.CaptureSession instead",
    ),
    "RequestEntry": (
        ".webpage.playwright.base",
        "RequestEntry",
        "RequestEntry is deprecated; use pyscraper.webpage.playwright.base.RequestEntry instead",
    ),
}

_LAZY_EXPORTS = {
    "HlsFile": (".hlsfile", "HlsFile"),
    "HlsFileError": (".hlsfile", "HlsFileError"),
    "WebPageCurlCffi": (".webpage.curl_cffi", "WebPage"),
    "WebPagePlaywrightChromium": (".webpage.playwright.chromium", "WebPage"),
    "WebPagePlaywrightFirefox": (".webpage.playwright.firefox", "WebPage"),
    "WebPagePlaywrightWebKit": (".webpage.playwright.webkit", "WebPage"),
    "WebPageSeleniumChrome": (".webpage.selenium.chrome", "WebPage"),
    "WebPageSeleniumFirefox": (".webpage.selenium.firefox", "WebPage"),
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
    "ExceptionTranslatedSession",
    "adopt_exception_translator",
    "compose_exception_translators",
    "apply_cookie_jar",
    "read_session_cookie_jar",
    "transform_session_cookie_jar",
    "mark_cookie_attributes",
    "parse_response_cookies",
    "PyscraperRequestsSession",
    "adopt_cookie_policy",
    "sync_response_cookies",
    "create_requests_session",
    "create_curl_cffi_session",
    "WebPageRequests",
    "WebPageCurl",
    "WebPageError",
    "WebPageRequestError",
    "WebPageConnectionError",
    "WebPageSSLError",
    "WebPageProxyError",
    "WebPageRequestTimeoutError",
    "WebPageConnectTimeoutError",
    "WebPageReadTimeoutError",
    "WebPageRedirectError",
    "WebPageResponseError",
    "WebPageClientError",
    "WebPageServerError",
    "WebPageTimeoutError",
    "WebPageNoSuchElementError",
    "WebPageClickInterceptedError",
    "WebPageStaleElementReferenceError",
    "WebPageBrowserError",
    "PyscraperError",
    "WebFile",
    "WebFileError",
    "WebFileRequestError",
    "WebFileConnectionError",
    "WebFileSSLError",
    "WebFileProxyError",
    "WebFileRequestTimeoutError",
    "WebFileConnectTimeoutError",
    "WebFileReadTimeoutError",
    "WebFileRedirectError",
    "WebFileResponseError",
    "WebFileClientError",
    "WebFileServerError",
    "WebFileSeekError",
    "HEADERS",
    "__version__",
]

_OPTIONAL_EXPORTS = (
    ("selenium", ("selenium",), ("WebPageSeleniumFirefox", "WebPageSeleniumChrome")),
    (
        "playwright",
        ("playwright",),
        (
            "CaptureSession",
            "RequestEntry",
            "WebPagePlaywrightChromium",
            "WebPagePlaywrightFirefox",
            "WebPagePlaywrightWebKit",
        ),
    ),
    ("curl-cffi", ("curl_cffi",), ("WebPageCurlCffi",)),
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
