import logging
import subprocess
from functools import cached_property

from pyscraper._deprecation import warn_deprecated
from pyscraper.webpage.base import (
    WebPage as BaseWebPage,
)
from pyscraper.webpage.base import WebPageConnectionError, WebPageError

logger = logging.getLogger(__name__)


class WebPage(BaseWebPage):
    @cached_property
    def html(self):
        try:
            return subprocess.run(
                ["curl", "--", self.url],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=True,
            ).stdout.decode(self.encoding or "utf-8")
        except (subprocess.CalledProcessError, OSError) as e:
            raise WebPageConnectionError(e) from e
        except (UnicodeDecodeError, LookupError) as e:
            raise WebPageError(e) from e

    @BaseWebPage.url.setter
    def url(self, value):
        BaseWebPage.url.fset(self, value)
        # Drop the cached curl result so a URL change refetches.
        self.__dict__.pop("html", None)


def __getattr__(name):
    if name == "WebPageCurl":
        warn_deprecated("pyscraper.webpage.curl.WebPageCurl", "pyscraper.webpage.curl.WebPage")
        return WebPage
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = ["WebPage"]
