"""File download public API."""

from .core import WebFile as WebFile
from .errors import WebFileClientError as WebFileClientError
from .errors import WebFileConnectionError as WebFileConnectionError
from .errors import WebFileConnectTimeoutError as WebFileConnectTimeoutError
from .errors import WebFileError as WebFileError
from .errors import WebFileProxyError as WebFileProxyError
from .errors import WebFileReadTimeoutError as WebFileReadTimeoutError
from .errors import WebFileRedirectError as WebFileRedirectError
from .errors import WebFileRequestError as WebFileRequestError
from .errors import WebFileRequestTimeoutError as WebFileRequestTimeoutError
from .errors import WebFileResponseError as WebFileResponseError
from .errors import WebFileSeekError as WebFileSeekError
from .errors import WebFileServerError as WebFileServerError
from .errors import WebFileSSLError as WebFileSSLError

__all__ = [
    "WebFile",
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
