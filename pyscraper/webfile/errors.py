from pyscraper.errors import PyscraperError


class WebFileError(PyscraperError):
    """Base class for WebFile failures.

    ``status_code`` carries the HTTP status when the failure originates
    from an HTTP response (see ``open_response``), otherwise None.
    """


class WebFileConnectionError(WebFileError):
    """A connection-level failure while requesting or reading a file.

    Request and read timeouts are included; the original exception is
    preserved as ``__cause__``.
    """


class WebFileClientError(WebFileError):
    """The server returned a 4xx client-error status.

    Attributes:
        status_code: The HTTP status code from the response.
    """


class WebFileServerError(WebFileError):
    """The server returned a 5xx server-error status.

    Attributes:
        status_code: The HTTP status code from the response.
    """


class WebFileSeekError(WebFileError):
    """A range-request seek was refused or is out of range."""
