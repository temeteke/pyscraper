"""Selenium backend with browser-specific variant submodules.

Each variant submodule exposes its canonical class as ``WebPage``. The
``WebPageSelenium*`` names re-exported here preserve the legacy module API.
"""

from . import base as _base
from .chrome import WebPage as WebPageSeleniumChrome
from .firefox import WebPage as WebPageSeleniumFirefox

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
WebPageSelenium = SeleniumWebPage
logger = _base.logger
webdriver = _base.webdriver

__all__ = [
    "SeleniumWebPage",
    "SeleniumWebPageElement",
    "WebDriverWait",
    "WebPageSelenium",
    "WebPageSeleniumChrome",
    "WebPageSeleniumFirefox",
    "logger",
    "webdriver",
]
