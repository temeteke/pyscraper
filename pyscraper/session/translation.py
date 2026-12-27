"""Explicit exception translation for raw HTTP sessions."""

from __future__ import annotations

import inspect
from functools import update_wrapper
from types import MethodType

from pyscraper.errors import ExceptionTranslator

_TRANSLATOR_ATTRIBUTE = "_pyscraper_exception_translator"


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


def adopt_exception_translator(session, exception_translator: ExceptionTranslator | None):
    """Install, update, or remove an exception translator on a session.

    The helper wraps and preserves the session's current ``request`` callable
    and signature. Reapplying it updates the translator without stacking
    wrappers; passing ``None`` removes an installed wrapper or leaves an
    unadapted session unchanged. A translated exception is raised with the
    original exception as its cause. Returning ``None`` or the original
    exception re-raises the original.
    """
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
