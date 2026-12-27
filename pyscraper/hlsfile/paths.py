from pathlib import Path
from urllib.parse import urlparse, urlunparse

from pyscraper.utils import safe_file_name_from_url


def _safe_basename(url):
    """Return a usable local filename for a URL basename."""
    return safe_file_name_from_url(url, "video")


def _apply_base_query_string(url, base_qs):
    """Append ``base_qs`` to ``url`` when it has no query string."""
    if base_qs:
        parsed = urlparse(url)
        if not parsed.query:
            return urlunparse(parsed._replace(query=base_qs))
    return url


def _validate_temp_directory(temp_directory, file_path):
    """Reject a scratch directory that ``shutil.rmtree`` must not remove.

    Raises ``ValueError`` for empty or whitespace-only values, ``.``, ``..``,
    the current working directory or its ancestors, the filesystem root, and the
    output file or its ancestors.
    """
    raw = str(temp_directory)
    if raw.rstrip("/\\").strip() in ("", ".", ".."):
        raise ValueError(f"Invalid temp_directory: {temp_directory!r}")
    resolved = Path(temp_directory).resolve()
    if resolved == resolved.parent:
        raise ValueError(f"Invalid temp_directory (filesystem root): {temp_directory!r}")
    cwd = Path.cwd().resolve()
    if resolved == cwd or resolved in cwd.parents:
        raise ValueError(
            f"Invalid temp_directory (current working directory or its ancestor): "
            f"{temp_directory!r}"
        )
    output = Path(file_path).resolve()
    if resolved == output or resolved in output.parents:
        raise ValueError(
            f"temp_directory {temp_directory!r} must not contain the output file {file_path!r}"
        )
    return Path(temp_directory)
