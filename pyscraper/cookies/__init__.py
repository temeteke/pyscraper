from .core import (
    Cookie,
    CookieDict,
    CookieInput,
    CookieJar,
    HostOnlyCookiePolicy,
    SameSite,
    coerce_cookie_jar,
)

__all__ = [
    "Cookie",
    "CookieDict",
    "CookieInput",
    "CookieJar",
    "HostOnlyCookiePolicy",
    "SameSite",
    "ScopedRequestsCookieJar",
    "coerce_cookie_jar",
]


def __getattr__(name):
    """Lazily expose requests-specific compatibility names."""
    if name == "ScopedRequestsCookieJar":
        from .requests_adapter import ScopedRequestsCookieJar

        globals()[name] = ScopedRequestsCookieJar
        return ScopedRequestsCookieJar
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
