"""Run the experimental server separately. Never changes installed tools or hooks."""

import argparse

from .server import Navigator

parser = argparse.ArgumentParser(allow_abbrev=False)
parser.add_argument("--enable-connect", action="store_true")
Navigator(enable_connect=parser.parse_args().enable_connect).serve_stdio()
