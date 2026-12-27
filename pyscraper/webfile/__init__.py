"""File download public API."""

import importlib

from pyscraper._deprecation import warn_deprecated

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

_DEPRECATED_EXPORTS = {
    "FileIOBase": (".base", "FileIOBase", "pyscraper.webfile.base.FileIOBase"),
    "MyTqdm": (".base", "MyTqdm", "pyscraper.webfile.base.MyTqdm"),
    "WebFileMixin": (".base", "WebFileMixin", "pyscraper.webfile.base.WebFileMixin"),
    "logger": (".base", "logger", "pyscraper.webfile.base.logger"),
    "_READ_CHUNK_SIZE": (".core", "_READ_CHUNK_SIZE", "pyscraper.webfile.core._READ_CHUNK_SIZE"),
    "_HEXDIGITS": (".naming", "_HEXDIGITS", "pyscraper.webfile.naming._HEXDIGITS"),
    "_parse_content_range": (
        ".range",
        "_parse_content_range",
        "pyscraper.webfile.range._parse_content_range",
    ),
    "_is_encoded_response": (
        ".range",
        "_is_encoded_response",
        "pyscraper.webfile.range._is_encoded_response",
    ),
    "_parse_header_params": (
        ".naming",
        "_parse_header_params",
        "pyscraper.webfile.naming._parse_header_params",
    ),
    "_has_invalid_percent_encoding": (
        ".naming",
        "_has_invalid_percent_encoding",
        "pyscraper.webfile.naming._has_invalid_percent_encoding",
    ),
    "_decode_extended_value": (
        ".naming",
        "_decode_extended_value",
        "pyscraper.webfile.naming._decode_extended_value",
    ),
    "_basename": (".naming", "_basename", "pyscraper.webfile.naming._basename"),
    "_is_valid_file_name": (
        ".naming",
        "_is_valid_file_name",
        "pyscraper.webfile.naming._is_valid_file_name",
    ),
    "_file_name_from_content_disposition": (
        ".naming",
        "_file_name_from_content_disposition",
        "pyscraper.webfile.naming._file_name_from_content_disposition",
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
