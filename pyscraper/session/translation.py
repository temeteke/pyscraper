"""Exception translation for HTTP session boundaries."""

from __future__ import annotations

import inspect
import warnings
from functools import update_wrapper
from types import MethodType

from pyscraper.errors import ExceptionTranslator

_TRANSLATOR_ATTRIBUTE = "_pyscraper_exception_translator"
_SESSION_METHODS = (
    "request",
    "get",
    "post",
    "put",
    "patch",
    "delete",
    "head",
    "options",
)


class _ExceptionTranslatorRequest:
    """Callable wrapper around a session's request method."""

    def __init__(self, session, original_request):
        self.session = session
        self.original_request = original_request
        instance_dict = getattr(session, "__dict__", {})
        self._original_in_instance_dict = "request" in instance_dict
        self._bound = (
            inspect.ismethod(original_request)
            and getattr(original_request, "__self__", None) is session
        )
        self._original_func = getattr(original_request, "__func__", None) if self._bound else None
        update_wrapper(self, original_request)
        self.__signature__ = inspect.signature(original_request)

    def __call__(self, *args, **kwargs):
        try:
            if self._bound:
                return self._original_func(self.session, *args, **kwargs)
            return self.original_request(*args, **kwargs)
        except Exception as exc:
            translator = getattr(self.session, _TRANSLATOR_ATTRIBUTE, None)
            if translator is None:
                raise
            translated = translator(exc, None)
            if translated is None or translated is exc:
                raise
            raise translated from exc


class ExceptionTranslatedSession:
    """A non-owning view that adds exception translation to a raw session.

    The wrapped session is held in :attr:`session`; wrapping itself does not
    modify it. :meth:`request` and the standard HTTP methods forward calls to
    the same named methods on the underlying session and translate exceptions
    raised by those calls. State, custom methods, and lifecycle operations are
    not forwarded; use :attr:`session` to access them directly.
    """

    __slots__ = ("_session", "_exception_translator")

    def __init__(self, session, exception_translator: ExceptionTranslator | None = None):
        if exception_translator is not None and not callable(exception_translator):
            raise TypeError("exception_translator must be callable or None")
        if not all(callable(getattr(session, name, None)) for name in _SESSION_METHODS):
            raise TypeError(
                "session must expose callable request, get, post, put, patch, delete, "
                "head, and options methods"
            )
        self._session = session
        self._exception_translator = exception_translator

    @property
    def session(self):
        """Return the unchanged session wrapped by this view."""
        return self._session

    @property
    def exception_translator(self) -> ExceptionTranslator | None:
        """Return this view's exception translator, if configured."""
        return self._exception_translator

    def _call(self, operation, *args, **kwargs):
        try:
            return operation(*args, **kwargs)
        except Exception as exc:
            translator = self._exception_translator
            if translator is None:
                raise
            translated = translator(exc, None)
            if translated is None or translated is exc:
                raise
            raise translated from exc

    def request(self, *args, **kwargs):
        return self._call(self._session.request, *args, **kwargs)

    def get(self, *args, **kwargs):
        return self._call(self._session.get, *args, **kwargs)

    def post(self, *args, **kwargs):
        return self._call(self._session.post, *args, **kwargs)

    def put(self, *args, **kwargs):
        return self._call(self._session.put, *args, **kwargs)

    def patch(self, *args, **kwargs):
        return self._call(self._session.patch, *args, **kwargs)

    def delete(self, *args, **kwargs):
        return self._call(self._session.delete, *args, **kwargs)

    def head(self, *args, **kwargs):
        return self._call(self._session.head, *args, **kwargs)

    def options(self, *args, **kwargs):
        return self._call(self._session.options, *args, **kwargs)


def compose_exception_translators(
    *translators: ExceptionTranslator | None,
) -> ExceptionTranslator:
    """Compose translators into one callback with first-match priority.

    Each callback receives the same original exception and default. The first
    callback returning an exception wins; ``None`` defers to the next callback
    or, when all defer, preserves the boundary's default behavior. ``None``
    arguments are ignored.
    """
    chain = []
    for translator in translators:
        if translator is None:
            continue
        if not callable(translator):
            raise TypeError("exception_translator must be callable or None")
        chain.append(translator)
    chain = tuple(chain)

    def composed(exception, default):
        for translator in chain:
            translated = translator(exception, default)
            if translated is not None:
                return translated
        return None

    return composed


def _remove_attribute(session, name):
    instance_dict = getattr(session, "__dict__", None)
    if instance_dict is not None:
        instance_dict.pop(name, None)
        return
    try:
        delattr(session, name)
    except AttributeError:
        pass


def _restore_original_request(session, wrapper):
    if wrapper._bound and not wrapper._original_in_instance_dict:
        _remove_attribute(session, "request")
        return
    if wrapper._bound:
        session.request = MethodType(wrapper._original_func, session)
    else:
        session.request = wrapper.original_request


def _warn_deprecated_exception_translator_option():
    warnings.warn(
        "exception_translator on session constructors and factories is deprecated; "
        "use ExceptionTranslatedSession(session, exception_translator) instead",
        DeprecationWarning,
        stacklevel=3,
    )


def _adopt_exception_translator(session, exception_translator: ExceptionTranslator | None):
    if exception_translator is not None and not callable(exception_translator):
        raise TypeError("exception_translator must be callable or None")
    current_request = getattr(session, "request", None)
    if not callable(current_request):
        raise TypeError("session must expose a callable request method")

    if isinstance(current_request, _ExceptionTranslatorRequest):
        if exception_translator is None:
            _restore_original_request(session, current_request)
            _remove_attribute(session, _TRANSLATOR_ATTRIBUTE)
            return session
        current_request.session = session
        setattr(session, _TRANSLATOR_ATTRIBUTE, exception_translator)
        return session

    if exception_translator is None:
        return session

    setattr(session, _TRANSLATOR_ATTRIBUTE, exception_translator)
    session.request = _ExceptionTranslatorRequest(session, current_request)
    return session


def adopt_exception_translator(session, exception_translator: ExceptionTranslator | None):
    """Deprecated helper that installs, updates, or removes a session translator.

    This compatibility API mutates the supplied session. New code should wrap
    sessions with :class:`ExceptionTranslatedSession` instead.
    """
    warnings.warn(
        "adopt_exception_translator() is deprecated; "
        "use ExceptionTranslatedSession(session, exception_translator) instead",
        DeprecationWarning,
        stacklevel=2,
    )
    return _adopt_exception_translator(session, exception_translator)


__all__ = [
    "ExceptionTranslatedSession",
    "adopt_exception_translator",
    "compose_exception_translators",
]
