"""Entry point for the ``tankobox`` command."""

import argparse
from collections.abc import Sequence


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="tankobox", description="Organize and read comics and manga."
    )
    parser.parse_args(argv)
    parser.print_help()
    return 0
