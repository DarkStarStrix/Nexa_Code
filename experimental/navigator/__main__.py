"""Run the experimental server separately. Never changes installed tools or hooks."""

from .server import Navigator

Navigator().serve_stdio()
