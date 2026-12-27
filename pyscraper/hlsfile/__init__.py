"""HLS download public API."""

import importlib

from pyscraper._deprecation import warn_deprecated

from . import _deps as _deps
from .core import HlsFile as HlsFile
from .errors import HlsFileError as HlsFileError

__all__ = ["HlsFile", "HlsFileError"]

_DEPRECATED_EXPORTS = {
    "HlsFileMixin": (".core", "HlsFileMixin", "pyscraper.hlsfile.core.HlsFileMixin"),
    "logger": (".core", "logger", "pyscraper.hlsfile.core.logger"),
    "ffmpy": (".core", "ffmpy", "pyscraper.hlsfile.core.ffmpy"),
    "m3u8": (".core", "m3u8", "pyscraper.hlsfile.core.m3u8"),
    "shutil": (".core", "shutil", "pyscraper.hlsfile.core.shutil"),
    "WebFile": ("pyscraper.webfile", "WebFile", "pyscraper.webfile.WebFile"),
    "WebFileClientError": (
        "pyscraper.webfile",
        "WebFileClientError",
        "pyscraper.webfile.WebFileClientError",
    ),
    "FileIOBase": (
        "pyscraper.webfile.base",
        "FileIOBase",
        "pyscraper.webfile.base.FileIOBase",
    ),
    "WebFileMixin": (
        "pyscraper.webfile.base",
        "WebFileMixin",
        "pyscraper.webfile.base.WebFileMixin",
    ),
    "MyTqdm": ("pyscraper.webfile.base", "MyTqdm", "pyscraper.webfile.base.MyTqdm"),
    "_HLS_INSTALL_HINT": (
        "._deps",
        "_HLS_INSTALL_HINT",
        "pyscraper.hlsfile._deps._HLS_INSTALL_HINT",
    ),
    "_safe_basename": (".paths", "_safe_basename", "pyscraper.hlsfile.paths._safe_basename"),
    "_apply_base_query_string": (
        ".paths",
        "_apply_base_query_string",
        "pyscraper.hlsfile.paths._apply_base_query_string",
    ),
    "_validate_temp_directory": (
        ".paths",
        "_validate_temp_directory",
        "pyscraper.hlsfile.paths._validate_temp_directory",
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
