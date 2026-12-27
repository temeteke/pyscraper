from pyscraper.errors import PyscraperError


class WebFileError(PyscraperError):
    """Base class for WebFile failures.

    ``status_code`` carries the HTTP status when the failure originates
    from an HTTP response (see ``open_response``), otherwise None.
    """


class WebFileRequestError(WebFileError):
    """Base class for transport-level failures while requesting a file."""


class WebFileConnectionError(WebFileRequestError):
    """A connection-level failure while requesting or reading a file.

    SSL and proxy failures derive from this class. Timeouts are a sibling
    under :class:`WebFileRequestError`, not connection errors. The original
    exception is preserved as ``__cause__``.
    """


class WebFileSSLError(WebFileConnectionError):
    """A TLS/SSL failure while requesting or reading a file."""


class WebFileProxyError(WebFileConnectionError):
    """A proxy failure while requesting or reading a file."""


class WebFileRequestTimeoutError(WebFileRequestError):
    """A request or read timeout of unspecified phase."""


class WebFileConnectTimeoutError(WebFileRequestTimeoutError):
    """Establishing the connection timed out."""


class WebFileReadTimeoutError(WebFileRequestTimeoutError):
    """Waiting for response data timed out."""


class WebFileRedirectError(WebFileRequestError):
    """The redirect limit was exceeded."""


class WebFileResponseError(WebFileError):
    """Base class for failures caused by an HTTP response status.

    Attributes:
        status_code: HTTP status code from the response.
        url: Response URL, or None when unavailable.
    """

    def __init__(self, *args, status_code=None, url=None):
        super().__init__(*args, status_code=status_code)
        self.url = url


class WebFileClientError(WebFileResponseError):
    """The server returned a 4xx client-error status."""


class WebFileServerError(WebFileResponseError):
    """The server returned a 5xx server-error status."""


class WebFileSeekError(WebFileError):
    """A range-request seek was refused or is out of range."""


__all__ = [
    "WebFileClientError",
    "WebFileConnectTimeoutError",
    "WebFileConnectionError",
    "WebFileError",
    "WebFileProxyError",
    "WebFileReadTimeoutError",
    "WebFileRedirectError",
    "WebFileRequestError",
    "WebFileRequestTimeoutError",
    "WebFileResponseError",
    "WebFileSeekError",
    "WebFileServerError",
    "WebFileSSLError",
]
