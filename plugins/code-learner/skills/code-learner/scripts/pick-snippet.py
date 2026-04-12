#!/usr/bin/env python3
"""
pick-snippet.py — Code Learner skill helper script

Usage examples:

  # Auto-detect dominant language in a repo
  python3 pick-snippet.py detect --repo /path/to/repo

  # Pick a snippet for a language (uses git strategy, falls back to file glob)
  python3 pick-snippet.py pick --lang go --repo /path/to/repo

  # Record constructs seen + optionally flag as weak spot
  python3 pick-snippet.py update --lang go --constructs "defer,goroutine"
  python3 pick-snippet.py update --lang go --constructs "channels" --weak

  # Show session summary
  python3 pick-snippet.py summary --lang go

  # Dry-run / test mode (no filesystem writes, safe for CI)
  python3 pick-snippet.py --test detect --repo .
  python3 pick-snippet.py --test pick --lang python --repo .
  python3 pick-snippet.py --test update --lang go --constructs "defer"
  python3 pick-snippet.py --test summary --lang go
"""

import argparse
import json
import os
import sys

# ---------------------------------------------------------------------------
# Module-level dry_run flag — set once from --test, threaded into every
# function that touches the filesystem.
# ---------------------------------------------------------------------------
dry_run: bool = False


# ---------------------------------------------------------------------------
# Argument parsing
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pick-snippet.py",
        description="Code Learner helper — pick snippets, track progress.",
    )
    parser.add_argument(
        "--test",
        action="store_true",
        default=False,
        help="Dry-run / test mode: no filesystem writes; safe for CI.",
    )

    subparsers = parser.add_subparsers(dest="subcommand", metavar="SUBCOMMAND")
    subparsers.required = True

    # --- detect ---
    detect_parser = subparsers.add_parser(
        "detect",
        help="Detect dominant language in a repo by file count.",
    )
    detect_parser.add_argument(
        "--repo",
        required=True,
        metavar="PATH",
        help="Path to the repository root to inspect.",
    )

    # --- pick ---
    pick_parser = subparsers.add_parser(
        "pick",
        help="Pick a code snippet for the given language.",
    )
    pick_parser.add_argument("--lang", required=True, metavar="LANG",
                             help="Language: 'go' or 'python'.")
    pick_parser.add_argument("--repo", required=True, metavar="PATH",
                             help="Path to the repository root.")

    # --- update ---
    update_parser = subparsers.add_parser(
        "update",
        help="Record seen constructs; optionally mark as weak spots.",
    )
    update_parser.add_argument("--lang", required=True, metavar="LANG")
    update_parser.add_argument(
        "--constructs",
        required=True,
        metavar="\"a,b,c\"",
        help="Comma-separated list of construct names seen.",
    )
    update_parser.add_argument(
        "--weak",
        action="store_true",
        default=False,
        help="Also record constructs as weak spots.",
    )

    # --- summary ---
    summary_parser = subparsers.add_parser(
        "summary",
        help="Print human-readable session stats.",
    )
    summary_parser.add_argument("--lang", required=True, metavar="LANG")

    return parser


# ---------------------------------------------------------------------------
# Subcommand stubs (to be filled in by later tasks)
# ---------------------------------------------------------------------------

def cmd_detect(args: argparse.Namespace) -> None:
    """Detect dominant programming language in --repo."""
    print(json.dumps({"error": "not implemented"}))


def cmd_pick(args: argparse.Namespace) -> None:
    """Pick a code snippet for --lang from --repo."""
    print(json.dumps({"error": "not implemented"}))


def cmd_update(args: argparse.Namespace) -> None:
    """Update progress: record seen constructs, optionally flag weak spots."""
    print(json.dumps({"error": "not implemented"}))


def cmd_summary(args: argparse.Namespace) -> None:
    """Print human-readable session summary for --lang."""
    print("not implemented")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

SUBCOMMAND_MAP = {
    "detect": cmd_detect,
    "pick": cmd_pick,
    "update": cmd_update,
    "summary": cmd_summary,
}


def main() -> None:
    global dry_run

    parser = build_parser()
    args = parser.parse_args()

    dry_run = args.test

    handler = SUBCOMMAND_MAP.get(args.subcommand)
    if handler is None:
        parser.print_help()
        sys.exit(1)

    handler(args)


if __name__ == "__main__":
    main()
