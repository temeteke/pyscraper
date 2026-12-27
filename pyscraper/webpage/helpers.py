"""Generic helpers shared by webpage backends."""

import os
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse


def _get_env_anycase(name):
    """Read environment variable with lowercase priority (Selenium convention).

    Selenium's ClientConfig.get_proxy_url reads lowercase first:

        os.environ.get("no_proxy", os.environ.get("NO_PROXY"))

    This helper applies the same convention to all proxy-related env vars.

    Args:
        name: Uppercase variable name (e.g. "HTTP_PROXY", "NO_PROXY")

    Returns:
        Value of the lowercase variant if set, otherwise uppercase, or None.
    """
    lower = name.lower()
    return os.environ.get(lower) or os.environ.get(name)


def merge_url_params(url, params: dict | None = None, encoding=None):
    """Merge additional query params into a URL.

    Existing query strings are preserved and ``params`` values overwrite
    same-named keys. Returns ``url`` unchanged when ``params`` is falsy.
    """
    if not params:
        return url
    parsed_url = urlparse(url)
    parsed_qs = parse_qs(parsed_url.query, keep_blank_values=True)
    parsed_qs.update(params)
    return urlunparse(
        parsed_url._replace(query=urlencode(parsed_qs, doseq=True, encoding=encoding))
    )


def configure_no_proxy_for_remote(remote_url):
    """Add a remote browser URL's host to ``no_proxy``/``NO_PROXY``."""
    parsed = urlparse(remote_url)
    host = parsed.hostname
    if not host:
        return
    netloc = f"[{host}]" if ":" in host else host
    if parsed.port is not None:
        netloc = f"{netloc}:{parsed.port}"

    tokens = []
    for key in ("no_proxy", "NO_PROXY"):
        current = os.environ.get(key)
        if not current:
            continue
        for token in current.split(","):
            token = token.strip()
            if token and token not in tokens:
                tokens.append(token)
    if netloc not in tokens:
        tokens.append(netloc)
    merged = ",".join(tokens)
    os.environ["no_proxy"] = merged
    os.environ["NO_PROXY"] = merged


def dump_html(html, file_stem=None):
    """Write ``html`` to ``<file_stem>.html`` and return its path."""
    if not file_stem:
        file_stem = datetime.now().strftime("%Y%m%d_%H%M%S")

    file_path = Path(file_stem + ".html")
    with file_path.open("w", encoding="utf-8") as f:
        f.write(html)

    return file_path


def capture_scroll_screenshots(stem_path, scroll_height, viewport_height, scroll_to, screenshot):
    """Scroll through a page and return paths of the saved screenshots."""
    files = []
    for scroll in iter_scroll_positions(scroll_height, viewport_height):
        scroll_to(scroll)
        png_path = Path(f"{stem_path}_{scroll}.png")
        screenshot(str(png_path))
        files.append(png_path)
    return files


def dump_with_scroll_screenshots(
    html,
    file_stem,
    scroll_height,
    viewport_height,
    scroll_to,
    screenshot,
):
    """Write HTML, then capture viewport screenshots down the page."""
    file_path = dump_html(html, file_stem)
    files = [file_path]
    stem_path = file_path.with_suffix("")
    files.extend(
        capture_scroll_screenshots(
            stem_path, scroll_height, viewport_height, scroll_to, screenshot
        )
    )
    return files


def iter_scroll_positions(scroll_height, viewport_height):
    """Yield scroll offsets covering ``scroll_height``.

    A non-positive viewport falls back to a single capture at offset 0
    so callers never loop forever when the viewport size is unavailable.
    """
    if scroll_height is None or scroll_height <= 0:
        return
    step = viewport_height if viewport_height and viewport_height > 0 else scroll_height
    scroll = 0
    while scroll < scroll_height:
        yield scroll
        scroll += step
