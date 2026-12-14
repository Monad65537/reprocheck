"""Command-line entry point for ReproCheck."""

import argparse
import json
import os
import sys
import tempfile
from contextlib import suppress
from importlib.metadata import version
from pathlib import Path

from .files import ScanError
from .report import format_text, scan


def score_threshold(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        value = -1
    if not 0 <= value <= 100:
        raise argparse.ArgumentTypeError("minimum score must be an integer from 0 to 100")
    return value


def write_report(destination: Path, report: str) -> None:
    if destination.absolute().drive.startswith("\\\\"):
        raise ValueError("output path must use a local drive")
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", newline="\n", dir=destination.parent, delete=False
        ) as stream:
            temporary = Path(stream.name)
            stream.write(report)
        os.replace(temporary, destination)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="reprocheck",
        description="Assess the static reproducibility evidence in a Python repository.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {version('reprocheck')}")
    commands = parser.add_subparsers(dest="command", required=True)
    scan_parser = commands.add_parser("scan", help="scan a local repository directory")
    scan_parser.add_argument("path", type=Path, help="directory to scan")
    scan_parser.add_argument(
        "--format", choices=("text", "json"), default="text", help="report format"
    )
    scan_parser.add_argument(
        "--output", type=Path, metavar="FILE", help="write the report to a file"
    )
    scan_parser.add_argument(
        "--min-score",
        type=score_threshold,
        metavar="INTEGER",
        help="exit with status 1 if the score is below this value (0–100)",
    )
    args = parser.parse_args(argv)

    try:
        report = scan(args.path)
    except ScanError as exc:
        print(f"reprocheck: {exc}", file=sys.stderr)
        return 2

    rendered = json.dumps(report, indent=2) + "\n" if args.format == "json" else format_text(report)
    try:
        if args.output is not None:
            write_report(args.output, rendered)
        elif args.format == "json" and (buffer := getattr(sys.stdout, "buffer", None)) is not None:
            buffer.write(rendered.encode("ascii"))
            buffer.flush()
        else:
            if args.format == "text" and (encoding := getattr(sys.stdout, "encoding", None)):
                rendered = rendered.encode(encoding, errors="backslashreplace").decode(encoding)
            print(rendered, end="", flush=True)
    except (OSError, ValueError) as exc:
        if args.output is None and isinstance(exc, OSError):
            # Prevent the interpreter from retrying a failed flush at shutdown.
            with suppress(OSError):
                sys.stdout.close()
        reason = exc.strerror if isinstance(exc, OSError) else "invalid path or output encoding"
        print(f"reprocheck: Cannot write report ({reason or 'output error'}).", file=sys.stderr)
        return 2

    return int(args.min_score is not None and report["overall_score"] < args.min_score)
