import importlib
from importlib.metadata import PackageNotFoundError, version
from importlib.util import find_spec

from .cookies import (
    Cookie as Cookie,
)
from .cookies import (
    CookieJar as CookieJar,
)
from .errors import PyscraperError as PyscraperError
from .webfile import WebFile as WebFile
from .webfile import WebFileError as WebFileError
from .webpage import WebPageError as WebPageError
from .webpage.requests import WebPage as WebPage

_LAZY_EXPORTS = {
    "HlsFile": (".hlsfile", "HlsFile"),
    "HlsFileError": (".hlsfile", "HlsFileError"),
}


def __getattr__(name):
    target = _LAZY_EXPORTS.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module_name, attr_name = target
    module = importlib.import_module(module_name, __name__)
    value = getattr(module, attr_name)
    globals()[name] = value
    return value


def __dir__():
    return sorted(set(globals()) | set(__all__))


try:
    __version__ = version("pyscraper")
except PackageNotFoundError:
    __version__ = "unknown"

_CORE_EXPORTS = [
    "Cookie",
    "CookieJar",
    "WebPage",
    "WebPageError",
    "PyscraperError",
    "WebFile",
    "WebFileError",
    "__version__",
]


def _optional_available(module_name):
    try:
        return find_spec(module_name) is not None
    except (ImportError, AttributeError, ValueError):
        return False


__all__ = list(_CORE_EXPORTS)
if all(_optional_available(module) for module in ("m3u8", "ffmpy")):
    __all__.extend(("HlsFile", "HlsFileError"))
