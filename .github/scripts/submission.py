"""Read a local submission without following paths outside the working directory."""

import argparse
from pathlib import Path


def read_body(value: str) -> str:
    path = Path(value).resolve()
    if not path.is_relative_to(Path.cwd()) or not path.is_file():
        raise argparse.ArgumentTypeError("expected a file in the working directory")
    return path.read_text(encoding="utf-8")
