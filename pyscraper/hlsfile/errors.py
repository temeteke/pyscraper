from pyscraper.errors import PyscraperError


class HlsFileError(PyscraperError):
    """Base class for HLS failures (e.g. encrypted streams).

    ``status_code`` is None for HLS-level failures. Segment download
    failures propagate as ``WebFile*`` errors carrying their own
    ``status_code``. No automatic transient/permanent classification
    is performed.
    """
