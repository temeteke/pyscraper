from pyscraper.utils import get_file_name_from_url


def test_get_file_name_from_url():
    assert get_file_name_from_url("https://example.com/path/video.m3u8?x=1") == "video.m3u8"
    assert get_file_name_from_url("https://example.com/") == ""
