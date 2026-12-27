import importlib

from pyscraper._deprecation import warn_deprecated

from .base import (
    WebPage,
    WebPageElement,
    WebPageParserMixin,
)
from .errors import (
    WebPageBrowserError,
    WebPageClickInterceptedError,
    WebPageClientError,
    WebPageConnectionError,
    WebPageConnectTimeoutError,
    WebPageError,
    WebPageNoSuchElementError,
    WebPageProxyError,
    WebPageReadTimeoutError,
    WebPageRedirectError,
    WebPageRequestError,
    WebPageRequestTimeoutError,
    WebPageResponseError,
    WebPageServerError,
    WebPageSSLError,
    WebPageStaleElementReferenceError,
    WebPageTimeoutError,
)

__all__ = [
    "WebPage",
    "WebPageBrowserError",
    "WebPageClickInterceptedError",
    "WebPageClientError",
    "WebPageConnectTimeoutError",
    "WebPageConnectionError",
    "WebPageElement",
    "WebPageError",
    "WebPageNoSuchElementError",
    "WebPageParserMixin",
    "WebPageProxyError",
    "WebPageReadTimeoutError",
    "WebPageRedirectError",
    "WebPageRequestError",
    "WebPageRequestTimeoutError",
    "WebPageResponseError",
    "WebPageServerError",
    "WebPageSSLError",
    "WebPageStaleElementReferenceError",
    "WebPageTimeoutError",
]

_DEPRECATED_HELPERS = {
    "configure_no_proxy_for_remote",
    "dump_html",
    "iter_scroll_positions",
    "merge_url_params",
}


def __getattr__(name):
    if name in _DEPRECATED_HELPERS:
        warn_deprecated(
            f"pyscraper.webpage.{name}",
            f"pyscraper.webpage.helpers.{name}",
        )
        helpers = importlib.import_module("pyscraper.webpage.helpers")
        return getattr(helpers, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
