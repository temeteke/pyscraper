"""Selenium backend with browser-specific variant submodules.

Each variant submodule exposes its canonical class as ``WebPage``. The
``WebPageSelenium*`` names remain deprecated compatibility aliases.
"""

import importlib

from pyscraper._deprecation import warn_deprecated

from . import base as _base

_HTML_SERIALIZE_SCRIPT = _base._HTML_SERIALIZE_SCRIPT
_RESERVED_CAPABILITY_KEYS = _base._RESERVED_CAPABILITY_KEYS
_SELENIUM_INSTALL_HINT = _base._SELENIUM_INSTALL_HINT
_filter_capabilities = _base._filter_capabilities
_normalize_proxy_for_selenium = _base._normalize_proxy_for_selenium
_proxy_from_env = _base._proxy_from_env
_translate_webdriver_error = _base._translate_webdriver_error
_wait_until = _base._wait_until
_wrap_webdriver_errors = _base._wrap_webdriver_errors
SeleniumWebPage = _base.SeleniumWebPage
SeleniumWebPageElement = _base.SeleniumWebPageElement
WebDriverWait = _base.WebDriverWait
logger = _base.logger
webdriver = _base.webdriver

__all__ = [
    "SeleniumWebPage",
    "SeleniumWebPageElement",
    "WebDriverWait",
    "logger",
    "webdriver",
]

_DEPRECATED_EXPORTS = {
    "WebPageSelenium": (
        ".base",
        "SeleniumWebPage",
        "pyscraper.webpage.selenium.base.SeleniumWebPage",
    ),
    "WebPageSeleniumChrome": (
        ".chrome",
        "WebPage",
        "pyscraper.webpage.selenium.chrome.WebPage",
    ),
    "WebPageSeleniumFirefox": (
        ".firefox",
        "WebPage",
        "pyscraper.webpage.selenium.firefox.WebPage",
    ),
}


def __getattr__(name):
    target = _DEPRECATED_EXPORTS.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module_name, attr_name, replacement = target
    module = importlib.import_module(module_name, __name__)
    value = getattr(module, attr_name)
    warn_deprecated(f"{__name__}.{name}", replacement)
    return value
