"""Experimental, session-local exploration of an immutable Nexa_Code index."""

from nexa_code._version import __version__ as base_version

if base_version != "0.5.7":
    raise ImportError(
        "This experiment requires the 0.5.7 runtime. Use experimental/run."
    )

from .session import Session  # noqa: E402

__all__ = ["Session"]
