from urllib.parse import urlparse


def get_file_name_from_url(url):
    """
    Extracts the file name from a URL.

    Args:
        url (str): The URL from which to extract the file name.

    Returns:
        str: The extracted file name.
    """
    return urlparse(url).path.split("/")[-1]
