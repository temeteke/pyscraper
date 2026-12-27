"""Playwright backend with browser-specific variant submodules.

Each variant submodule exposes its canonical class as ``WebPage``. The
``WebPagePlaywright*`` names remain deprecated compatibility aliases.
"""

import importlib

from pyscraper._deprecation import warn_deprecated

from . import base as _base

_PLAYWRIGHT_INSTALL_HINT = _base._PLAYWRIGHT_INSTALL_HINT
_translate_playwright_error = _base._translate_playwright_error
_wrap_playwright_errors = _base._wrap_playwright_errors
CaptureSession = _base.CaptureSession
PlaywrightError = _base.PlaywrightError
PlaywrightTimeoutError = _base.PlaywrightTimeoutError
PlaywrightWebPage = _base.PlaywrightWebPage
PlaywrightWebPageElement = _base.PlaywrightWebPageElement
RequestEntry = _base.RequestEntry
logger = _base.logger

__all__ = [
    "CaptureSession",
    "PlaywrightError",
    "PlaywrightTimeoutError",
    "PlaywrightWebPage",
    "PlaywrightWebPageElement",
    "RequestEntry",
    "logger",
]

_DEPRECATED_EXPORTS = {
    "WebPagePlaywright": (
        ".base",
        "PlaywrightWebPage",
        "pyscraper.webpage.playwright.base.PlaywrightWebPage",
    ),
    "WebPagePlaywrightChromium": (
        ".chromium",
        "WebPage",
        "pyscraper.webpage.playwright.chromium.WebPage",
    ),
    "WebPagePlaywrightFirefox": (
        ".firefox",
        "WebPage",
        "pyscraper.webpage.playwright.firefox.WebPage",
    ),
    "WebPagePlaywrightWebKit": (
        ".webkit",
        "WebPage",
        "pyscraper.webpage.playwright.webkit.WebPage",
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
