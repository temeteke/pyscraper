"""Shared desktop User-Agent generation for pyscraper sessions."""

from functools import lru_cache

from fake_useragent import UserAgent


@lru_cache(maxsize=8)
def _user_agent_provider(cls):
    """Return a cached ``UserAgent`` provider.

    Only the provider (which loads fake_useragent's browser data) is cached;
    every call to :func:`random_user_agent` still reads ``.random`` for a
    fresh User-Agent string.

    The cache is keyed by the provider class so tests that patch ``UserAgent``
    with a fresh mock never reuse an instance created in an earlier test,
    while production code shares a single provider.
    """
    return cls(platforms="desktop")


def random_user_agent():
    """Return a fresh random desktop User-Agent string."""
    return _user_agent_provider(UserAgent).random
