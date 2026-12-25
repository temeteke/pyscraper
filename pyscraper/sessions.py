"""Public HTTP session helpers: cookie scoping and session factories."""

from __future__ import annotations

import importlib
from types import MethodType

from pyscraper.cookies.http_headers import sync_response_cookies
from pyscraper.cookies.requests_adapter import _apply_host_only_cookie_policy

_CURL_CFFI_INSTALL_HINT = (
    "curl_cffi support requires the optional 'curl-cffi' extra. "
    'Install it with: pip install "pyscraper[curl-cffi]"'
)


def _load_curl_cffi_requests():
    try:
        return importlib.import_module("curl_cffi.requests")
    except ImportError as exc:
        raise ImportError(_CURL_CFFI_INSTALL_HINT) from exc


def _requests_keep_cookie_header(session, request):
    return any(str(key).lower() == "cookie" for key in getattr(request, "headers", ())) or any(
        str(key).lower() == "cookie" for key in session.headers
    )


def _validate_adoptable_cookies(session):
    from collections.abc import Mapping

    from pyscraper.cookies.session_store import resolve_http_cookie_jar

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
        keep_header = _requests_keep_cookie_header(self, request)
        prepared = original_prepare_request(request)
        _apply_host_only_cookie_policy(prepared, keep_existing_header=keep_header)
        return prepared

    def send(self, request, **kwargs):
        response = original_send(request, **kwargs)
        sync_response_cookies(self, response)
        return response

    session.prepare_request = MethodType(prepare_request, session)
    session.send = MethodType(send, session)
    session._pyscraper_cookie_policy_adopted = True


def adopt_cookie_policy(session, *, backend=None):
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
    if backend not in (None, "requests"):
        raise ValueError(f"Unsupported backend: {backend!r}")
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
    **session_kwargs,
):
    """Create a requests session with pyscraper's cookie policy and options.

    ``session_class`` may be a derived class such as CloudScraper. Pass
    ``adapter_factory`` when a custom session class owns its adapters and
    ``response_class`` should not replace them. ``adapter_factory(session)``
    may either mount adapters itself and return ``None`` or return an adapter
    (or a ``{prefix: adapter}`` mapping). Custom ``response_class`` values
    must be constructible without arguments and expose ``__dict__``.
    """
    import requests

    if session_class is None:
        session_class = requests.Session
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
        from pyscraper.cookies.session_store import apply_cookie_jar

        apply_cookie_jar(session, cookies, url=url)
    adopt_cookie_policy(session, backend="requests")
    return session


def create_curl_cffi_session(
    *,
    session_class=None,
    response_class=None,
    impersonate=None,
    cookies=None,
    headers=None,
    url=None,
    **session_kwargs,
):
    """Create a native curl_cffi session with pyscraper cookie conversion.

    Redirects, authentication handling, and cookie scoping are left entirely
    to curl_cffi/libcurl. Use :func:`mark_cookie_attributes` or
    :func:`sync_response_cookies` explicitly if response attribute metadata is
    needed for direct session usage.
    """
    curl_requests = _load_curl_cffi_requests()
    if session_class is None:
        session_class = curl_requests.Session
    if impersonate is not None:
        session_kwargs["impersonate"] = impersonate
    if response_class is not None:
        session_kwargs["response_class"] = response_class
    session = session_class(**session_kwargs)
    if headers:
        session.headers.update(headers)
    if cookies is not None:
        from pyscraper.cookies.session_store import apply_cookie_jar

        apply_cookie_jar(session, cookies, url=url)
    return session
