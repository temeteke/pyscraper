"""Case-insensitive header helpers shared by the session layer."""

from __future__ import annotations


def header_name(key):
    return str(key).lower()


def has_header(container, name):
    """Return whether *container* has a header key matching *name*."""
    target = header_name(name)
    return any(header_name(key) == target for key in container)


def header_value(container, name):
    """Return the value of a header matching *name*, or None when absent."""
    target = header_name(name)
    for key, value in container.items():
        if header_name(key) == target:
            return value
    return None
