"""Playwright backend with browser-specific variant submodules.

Each variant submodule exposes its canonical class as ``WebPage``. The
``WebPagePlaywright*`` names re-exported here preserve the legacy module API.
"""

from . import base as _base
from .chromium import WebPage as WebPagePlaywrightChromium
from .firefox import WebPage as WebPagePlaywrightFirefox
from .webkit import WebPage as WebPagePlaywrightWebKit

_PLAYWRIGHT_INSTALL_HINT = _base._PLAYWRIGHT_INSTALL_HINT
_translate_playwright_error = _base._translate_playwright_error
_wrap_playwright_errors = _base._wrap_playwright_errors
CaptureSession = _base.CaptureSession
PlaywrightError = _base.PlaywrightError
PlaywrightTimeoutError = _base.PlaywrightTimeoutError
PlaywrightWebPage = _base.PlaywrightWebPage
PlaywrightWebPageElement = _base.PlaywrightWebPageElement
RequestEntry = _base.RequestEntry
WebPagePlaywright = PlaywrightWebPage
logger = _base.logger

__all__ = [
    "CaptureSession",
    "PlaywrightError",
    "PlaywrightTimeoutError",
    "PlaywrightWebPage",
    "PlaywrightWebPageElement",
    "RequestEntry",
    "WebPagePlaywright",
    "WebPagePlaywrightChromium",
    "WebPagePlaywrightFirefox",
    "WebPagePlaywrightWebKit",
    "logger",
]
