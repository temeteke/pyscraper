"""Selenium backend with browser-specific variant submodules.

Each variant submodule exposes its canonical class as ``WebPage``.
"""

from . import chrome as chrome
from . import firefox as firefox

__all__ = []
