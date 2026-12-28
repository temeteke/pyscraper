"""Optional pyscraper-owned curl_cffi session."""

from .cookies import SessionCookieMixin
from .headers import has_header
from .user_agent import random_user_agent

try:
    import curl_cffi.requests
except ImportError as exc:
    if (exc.name or "").split(".")[0] != "curl_cffi":
        raise
    raise ImportError(
        "curl_cffi support requires the optional 'curl-cffi' extra. "
        'Install it with: pip install "pyscraper[curl-cffi]"'
    ) from exc


class Session(SessionCookieMixin, curl_cffi.requests.Session):
    """curl_cffi.requests.Session owned by pyscraper with session cookie methods."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if getattr(self, "impersonate", None) is not None:
            return
        if not has_header(self.headers, "User-Agent"):
            self.headers["User-Agent"] = random_user_agent()


__all__ = ["Session"]
