"""Consumer-side session cookie state shared by HTTP pages and files."""

from __future__ import annotations

from threading import RLock

from pyscraper.cookies.model import CookieJar, coerce_cookie_jar
from pyscraper.cookies.session_store import (
    _read_session_cookie_jar,
    _transform_session_cookie_jar,
)

from .cookies import _try_resolve_session_cookie_adapter


class SessionCookieState:
    """Canonical cookie jar synchronized with one consumer's bound session."""

    def __init__(self):
        self.lock = RLock()
        self.jar = CookieJar()
        self.session = None

    def initialize(self, cookies=None, *, url=None):
        with self.lock:
            self.jar = coerce_cookie_jar(cookies, url=url)
            self.session = None

    def read_session(self, session, *, url=None):
        adapter = _try_resolve_session_cookie_adapter(session)
        if adapter is not None:
            return adapter.read(url=url)
        return _read_session_cookie_jar(session, url=url)

    def harvest(self, session, *, url=None):
        if session is None:
            return
        with self.lock:
            incoming = self.read_session(session, url=url)
            if incoming is not None:
                self.jar.replace(incoming)

    def bind(self, session, *, url=None):
        with self.lock:

            def merge_into(merged):
                for cookie in self.jar:
                    merged.add(cookie)
                return merged

            adapter = _try_resolve_session_cookie_adapter(session)
            if adapter is not None:
                merged = adapter.transform(merge_into, url=url)
            else:
                merged = _transform_session_cookie_jar(session, merge_into, url=url)
            if merged is not None:
                self.jar.replace(merged)
            self.session = session

    def refresh(self, session, *, url=None):
        with self.lock:
            if session is not None and self.session is session:
                incoming = self.read_session(session, url=url)
                if incoming is not None:
                    self.jar.replace(incoming)
            return self.jar

    def replace(self, cookies, *, url=None):
        with self.lock:
            self.jar.replace(coerce_cookie_jar(cookies, url=url))

    def snapshot(self, session, *, url=None):
        with self.lock:
            self.refresh(session, url=url)
            return self.jar.copy()
