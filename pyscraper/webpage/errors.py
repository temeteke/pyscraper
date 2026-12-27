from pyscraper.errors import PyscraperError


class WebPageError(PyscraperError):
    """Base class for WebPage failures.

    ``status_code`` defaults to None: browser interaction failures do not
    originate from an HTTP response.
    """


class WebPageRequestError(WebPageError):
    """Base class for transport-level failures while requesting a page."""


class WebPageConnectionError(WebPageRequestError):
    """A connection-level failure while fetching a page.

    SSL and proxy failures derive from this class. Request timeouts are a
    sibling under :class:`WebPageRequestError`, not connection errors.
    ``status_code`` is None because no HTTP response was received. The
    original exception is preserved as ``__cause__``.
    """


class WebPageSSLError(WebPageConnectionError):
    """A TLS/SSL failure while requesting a page."""


class WebPageProxyError(WebPageConnectionError):
    """A proxy failure while requesting a page."""


class WebPageRequestTimeoutError(WebPageRequestError):
    """A request timeout of unspecified phase."""


class WebPageConnectTimeoutError(WebPageRequestTimeoutError):
    """Establishing the connection timed out."""


class WebPageReadTimeoutError(WebPageRequestTimeoutError):
    """Waiting for response data timed out."""


class WebPageRedirectError(WebPageRequestError):
    """The redirect limit was exceeded."""


class WebPageResponseError(WebPageError):
    """Base class for failures caused by an HTTP response status.

    Attributes:
        status_code: HTTP status code from the response.
        url: Response URL, or None when unavailable.
    """

    def __init__(self, *args, status_code=None, url=None):
        super().__init__(*args, status_code=status_code)
        self.url = url


class WebPageClientError(WebPageResponseError):
    """The server returned a 4xx client-error status."""


class WebPageServerError(WebPageResponseError):
    """The server returned a 5xx server-error status."""


class WebPageTimeoutError(WebPageError):
    """A browser wait for an element or a clickable state timed out."""


class WebPageNoSuchElementError(WebPageError):
    """An element referenced by XPath could not be found."""


class WebPageClickInterceptedError(WebPageError):
    """A click was intercepted by another element (e.g. an overlay)."""


class WebPageStaleElementReferenceError(WebPageError):
    """A referenced element is no longer attached to the DOM."""


class WebPageBrowserError(WebPageError):
    """Any other browser automation failure, wrapped with its cause."""


__all__ = [
    "WebPageBrowserError",
    "WebPageClickInterceptedError",
    "WebPageClientError",
    "WebPageConnectTimeoutError",
    "WebPageConnectionError",
    "WebPageError",
    "WebPageNoSuchElementError",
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
