"""Command-line interface: ``odfkit FILE [-f md|text|json] [-o OUT]``.

Exits 0 on success, 2 on a broken/unreadable input (printing a clear message to
stderr — the library contract is that malformed input raises :class:`OdfError`,
which the CLI turns into a friendly error rather than a traceback).
"""

from __future__ import annotations

import argparse
import sys

from . import __version__, extract
from ._zip import OdfError
from .render import to_json, to_markdown, to_text

__all__ = ["main"]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="odfkit",
        description="Extract structured text from ODF files (.odt/.ods/.odp).",
    )
    parser.add_argument("file", help="path to the ODF file")
    parser.add_argument(
        "-f",
        "--format",
        choices=["md", "text", "json"],
        default="md",
        help="output format (default: md)",
    )
    parser.add_argument("-o", "--output", help="write to this file instead of stdout")
    parser.add_argument("--version", action="version", version=f"odfkit {__version__}")
    args = parser.parse_args(argv)

    try:
        doc = extract(args.file)
    except OdfError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"error: cannot read {args.file!r}: {exc}", file=sys.stderr)
        return 2

    if args.format == "md":
        out = to_markdown(doc)
    elif args.format == "text":
        out = to_text(doc)
    else:
        out = to_json(doc)

    if args.output:
        with open(args.output, "w", encoding="utf-8") as fh:
            fh.write(out + "\n")
    else:
        print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
