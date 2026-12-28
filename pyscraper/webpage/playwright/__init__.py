"""Playwright backend with browser-specific variant submodules.

Each variant submodule exposes its canonical class as ``WebPage``.
"""

from . import chromium as chromium
from . import firefox as firefox
from . import webkit as webkit

__all__ = []
