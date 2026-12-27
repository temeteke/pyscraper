import importlib

_HLS_INSTALL_HINT = (
    "HLS support requires the optional 'hls' extra. "
    'Install it with: pip install "pyscraper[hls]"'
)

try:
    ffmpy = importlib.import_module("ffmpy")
except ImportError as exc:
    if (exc.name or "").split(".")[0] != "ffmpy":
        raise
    raise ImportError(_HLS_INSTALL_HINT) from exc

try:
    m3u8 = importlib.import_module("m3u8")
except ImportError as exc:
    if (exc.name or "").split(".")[0] != "m3u8":
        raise
    raise ImportError(_HLS_INSTALL_HINT) from exc
