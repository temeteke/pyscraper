import warnings


def warn_deprecated(name, replacement):
    """Emit a consistent DeprecationWarning for a compatibility alias."""
    warnings.warn(
        f"{name} is deprecated; use {replacement} instead",
        DeprecationWarning,
        stacklevel=3,
    )
