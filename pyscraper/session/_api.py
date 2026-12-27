"""Public HTTP session helpers: cookie scoping and session factories."""

from __future__ import annotations

from types import MethodType

from pyscraper.errors import ExceptionTranslator

from .requests import (
    Session as RequestsSession,
)
from .requests import (
    apply_requests_cookie_policy,
    sync_requests_response_cookies,
)
from .translation import (
    _adopt_exception_translator,
    _warn_deprecated_exception_translator_option,
)


def _validate_adoptable_cookies(session):
    from collections.abc import Mapping

    from pyscraper.cookies.store import resolve_http_cookie_jar

    raw = getattr(session, "cookies", None)
    native = resolve_http_cookie_jar(raw)
    if native is not None:
        cookies = list(native)
    elif isinstance(raw, Mapping):
        if raw:
            raise ValueError(
                "Cannot adopt a session with domainless mapping cookies; "
                "apply cookies with a domain or URL first"
            )
        return
    else:
        return
    domainless = [
        getattr(cookie, "name", "")
        for cookie in cookies
        if not (getattr(cookie, "domain", "") or "")
    ]
    if domainless:
        names = ", ".join(name for name in domainless if name) or "<unnamed>"
        raise ValueError(
            "Cannot adopt a session with domainless cookies "
            f"({names}); set a domain or use apply_cookie_jar(session, cookies, url=...)"
        )


def _adopt_requests_session(session):
    if getattr(session, "_pyscraper_cookie_policy_adopted", False):
        return
    original_prepare_request = session.prepare_request
    original_send = session.send

    def prepare_request(self, request):
        return apply_requests_cookie_policy(self, request, original_prepare_request)

    def send(self, request, **kwargs):
        return sync_requests_response_cookies(self, request, original_send, **kwargs)

    session.prepare_request = MethodType(prepare_request, session)
    session.send = MethodType(send, session)
    session._pyscraper_cookie_policy_adopted = True


def adopt_cookie_policy(session):
    """Install pyscraper's host-only cookie policy on a requests session.

    The same session instance is returned. Its original class, cookie container
    identity, custom request preparation, and ownership are preserved. Adoption
    is idempotent and never closes the session.

    curl_cffi sessions already delegate cookie scoping and redirects to
    curl_cffi/libcurl; use them natively instead of wrapping them here.
    """
    import requests

    if not isinstance(session, requests.Session):
        raise ValueError(
            "adopt_cookie_policy supports requests.Session only; "
            "curl_cffi sessions handle cookies natively"
        )
    if getattr(session, "_pyscraper_cookie_policy_adopted", False):
        return session
    _validate_adoptable_cookies(session)
    _adopt_requests_session(session)
    return session


class _ResponseClassAdapter:
    """Build a requests adapter returning a custom Response subclass."""

    def __new__(cls, response_class):
        import requests

        class ResponseClassAdapter(requests.adapters.HTTPAdapter):
            def build_response(self, req, resp):
                response = super().build_response(req, resp)
                if not isinstance(response, response_class):
                    custom = response_class()
                    custom.__dict__.update(response.__dict__)
                    response = custom
                return response

        return ResponseClassAdapter()


def create_requests_session(
    *,
    session_class=None,
    response_class=None,
    adapter_factory=None,
    cookies=None,
    headers=None,
    url=None,
    exception_translator: ExceptionTranslator | None = None,
    **session_kwargs,
):
    """Create a requests session with pyscraper's cookie policy and options.

    ``session_class`` may be a derived class such as CloudScraper. Pass
    ``adapter_factory`` when a custom session class owns its adapters and
    ``response_class`` should not replace them. ``adapter_factory(session)``
    may either mount adapters itself and return ``None`` or return an adapter
    (or a ``{prefix: adapter}`` mapping). Custom ``response_class`` values
    must be constructible without arguments and expose ``__dict__``. The
    deprecated ``exception_translator`` option adopts a translator on the
    returned session in place; use :class:`ExceptionTranslatedSession` for new
    code instead.
    """
    import requests

    if session_class is None:
        session_class = RequestsSession
    session = session_class(**session_kwargs)
    if adapter_factory is not None:
        adapter = adapter_factory(session)
        if isinstance(adapter, dict):
            for prefix, item in adapter.items():
                session.mount(prefix, item)
        elif adapter is not None:
            session.mount("http://", adapter)
            session.mount("https://", adapter)
    elif response_class is not None:
        existing = [
            session.get_adapter("http://example.invalid/"),
            session.get_adapter("https://example.invalid/"),
        ]
        if any(type(item) is not requests.adapters.HTTPAdapter for item in existing):
            raise ValueError(
                "response_class requires adapter_factory for a session with custom adapters"
            )
        adapter = _ResponseClassAdapter(response_class)
        session.mount("http://", adapter)
        session.mount("https://", adapter)

    if headers:
        session.headers.update(headers)
    if cookies is not None:
        from pyscraper.cookies.store import apply_cookie_jar

        apply_cookie_jar(session, cookies, url=url)
    adopt_cookie_policy(session)
    if exception_translator is not None:
        _warn_deprecated_exception_translator_option()
        _adopt_exception_translator(session, exception_translator)
    return session


def create_curl_cffi_session(
    *,
    session_class=None,
    response_class=None,
    impersonate=None,
    cookies=None,
    headers=None,
    url=None,
    exception_translator: ExceptionTranslator | None = None,
    **session_kwargs,
):
    """Create a curl_cffi session with pyscraper cookie conversion.

    The default session class is the owned
    ``pyscraper.session.curl_cffi.Session`` subclass, which adds session cookie
    methods. A supplied ``session_class`` is instantiated directly without
    wrapping or subclassing; known curl_cffi subclasses still work with the
    module-level cookie helpers. The deprecated ``exception_translator``
    option adopts a translator on the returned session in place; use
    :class:`ExceptionTranslatedSession` for new code instead. Redirects,
    authentication, and cookie scoping are left to curl_cffi/libcurl. Use
    :func:`mark_cookie_attributes` or :func:`sync_response_cookies`
    explicitly if response attribute metadata is needed for direct session
    usage.
    """
    if session_class is None:
        from .curl_cffi import Session as CurlCffiSession

        session_class = CurlCffiSession
    if impersonate is not None:
        session_kwargs["impersonate"] = impersonate
    if response_class is not None:
        session_kwargs["response_class"] = response_class
    session = session_class(**session_kwargs)
    if headers:
        session.headers.update(headers)
    if cookies is not None:
        from pyscraper.cookies.store import apply_cookie_jar

        apply_cookie_jar(session, cookies, url=url)
    if exception_translator is not None:
        _warn_deprecated_exception_translator_option()
        _adopt_exception_translator(session, exception_translator)
    return session
