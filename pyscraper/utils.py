from urllib.parse import urlparse


class URLComparisonMixin:
    """URL-based string/hash/equality semantics for URL-backed objects."""

    def __str__(self):
        return self.url

    __hash__ = None  # unhashable by design: url changes after open()

    def __eq__(self, other):
        if not isinstance(other, self.__class__):
            return NotImplemented
        return self.url == other.url


def get_file_name_from_url(url):
    """
    Extracts the file name from a URL.

    Args:
        url (str): The URL from which to extract the file name.

    Returns:
        str: The extracted file name.
    """
    return urlparse(url).path.split("/")[-1]


def safe_file_name_from_url(url, default):
    basename = get_file_name_from_url(url)
    if basename in ("", ".", "..") or any(ord(char) < 32 or ord(char) == 127 for char in basename):
        return default
    return basename
