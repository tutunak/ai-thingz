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
import ast
import json
import os
import pathlib
import re
import sys
from datetime import date

# ---------------------------------------------------------------------------
# Module-level dry_run flag — set once from --test, threaded into every
# function that touches the filesystem.
# ---------------------------------------------------------------------------
dry_run: bool = False

# ---------------------------------------------------------------------------
# Progress file location
# ---------------------------------------------------------------------------
PROGRESS_DIR = pathlib.Path.home() / ".claude" / "code-learner"


def _progress_path(lang: str) -> pathlib.Path:
    return PROGRESS_DIR / f"{lang}.json"


def _default_progress(lang: str) -> dict:
    return {
        "language": lang,
        "level": "mechanics",
        "seen_constructs": [],
        "weak_spots": [],
        "snippet_count": 0,
        "last_session": "",
    }


# ---------------------------------------------------------------------------
# Progress I/O
# ---------------------------------------------------------------------------

def load_progress(lang: str) -> dict:
    """Read ~/.claude/code-learner/<lang>.json; return defaults if missing."""
    path = _progress_path(lang)
    if not path.exists():
        return _default_progress(lang)
    try:
        with path.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
        # Ensure all expected keys are present (forward-compat with older files)
        defaults = _default_progress(lang)
        for key, val in defaults.items():
            data.setdefault(key, val)
        return data
    except (json.JSONDecodeError, OSError):
        return _default_progress(lang)


def save_progress(lang: str, data: dict, dry_run: bool) -> None:
    """Write progress dict to ~/.claude/code-learner/<lang>.json.

    If dry_run=True, prints what would be written and skips the actual write.
    """
    path = _progress_path(lang)
    payload = json.dumps(data, indent=2)
    if dry_run:
        print(f"[dry-run] would write {path}:")
        print(payload)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        fh.write(payload + "\n")


# ---------------------------------------------------------------------------
# Construct detection
# ---------------------------------------------------------------------------

def detect_constructs_python(source: str, filepath: str) -> list:
    """Detect top-level constructs in Python source using ast.parse().

    Returns a list of dicts:
      {"name": str, "kind": "function"|"async_function"|"class",
       "signature": str, "line_start": int, "line_end": int}
    """
    try:
        tree = ast.parse(source, filename=filepath)
    except SyntaxError:
        return []

    results = []
    lines = source.splitlines()

    for node in ast.iter_child_nodes(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if isinstance(node, ast.AsyncFunctionDef):
                kind = "async_function"
            elif isinstance(node, ast.FunctionDef):
                kind = "function"
            else:
                kind = "class"

            line_start = node.lineno
            line_end = node.end_lineno if hasattr(node, "end_lineno") else node.lineno

            # Build a signature from the source line
            sig_line = lines[line_start - 1].strip() if line_start <= len(lines) else ""

            results.append({
                "name": node.name,
                "kind": kind,
                "signature": sig_line,
                "line_start": line_start,
                "line_end": line_end,
            })

    return results


# Go keyword patterns to detect in function/method bodies
_GO_KEYWORDS = ["defer", "go", "chan", "select", "interface"]

# Pattern: top-level function  func FuncName(
_RE_GO_FUNC = re.compile(r'^func\s+(\w+)\s*\(', re.MULTILINE)
# Pattern: method receiver  func (recv Type) MethodName(
_RE_GO_METHOD = re.compile(r'^func\s+\([^)]+\)\s*(\w+)\s*\(', re.MULTILINE)
# Pattern: top-level type declaration  type Name struct|interface
_RE_GO_TYPE = re.compile(r'^type\s+(\w+)\s+(struct|interface)', re.MULTILINE)


def _find_go_func_end(lines: list, start_idx: int) -> int:
    """Find the closing brace of a Go function starting at start_idx (0-based).

    Returns the 1-based line number of the closing brace, or the last line if
    the closing brace is not found.
    """
    depth = 0
    for i in range(start_idx, len(lines)):
        depth += lines[i].count("{") - lines[i].count("}")
        if i >= start_idx and depth <= 0:
            return i + 1  # 1-based
    return len(lines)


def detect_constructs_go(source: str, filepath: str) -> list:
    """Detect constructs in Go source via regex.

    Returns a list of dicts:
      {"name": str, "kind": "function"|"method"|"type"|"keyword",
       "signature": str, "line_start": int, "line_end": int}

    Known limitations: generics and embedded structs not handled.
    """
    results = []
    lines = source.splitlines()

    def _line_of(pos: int) -> int:
        """Return 1-based line number for a character position in source."""
        return source[:pos].count("\n") + 1

    # Top-level functions
    for m in _RE_GO_FUNC.finditer(source):
        name = m.group(1)
        line_start = _line_of(m.start())
        line_end = _find_go_func_end(lines, line_start - 1)
        sig_line = lines[line_start - 1].rstrip()
        results.append({
            "name": name,
            "kind": "function",
            "signature": sig_line,
            "line_start": line_start,
            "line_end": line_end,
        })

    # Method receivers
    for m in _RE_GO_METHOD.finditer(source):
        name = m.group(1)
        line_start = _line_of(m.start())
        line_end = _find_go_func_end(lines, line_start - 1)
        sig_line = lines[line_start - 1].rstrip()
        results.append({
            "name": name,
            "kind": "method",
            "signature": sig_line,
            "line_start": line_start,
            "line_end": line_end,
        })

    # Top-level type declarations
    for m in _RE_GO_TYPE.finditer(source):
        name = m.group(1)
        line_start = _line_of(m.start())
        # Find the closing brace for struct/interface body
        line_end = _find_go_func_end(lines, line_start - 1)
        sig_line = lines[line_start - 1].rstrip()
        results.append({
            "name": name,
            "kind": "type",
            "signature": sig_line,
            "line_start": line_start,
            "line_end": line_end,
        })

    # Keyword constructs detected anywhere in the source
    seen_keywords: set = set()
    for kw in _GO_KEYWORDS:
        pattern = re.compile(r'\b' + kw + r'\b')
        if pattern.search(source):
            if kw not in seen_keywords:
                seen_keywords.add(kw)
                # Find first occurrence for line reference
                m = pattern.search(source)
                line_start = _line_of(m.start())
                results.append({
                    "name": kw,
                    "kind": "keyword",
                    "signature": kw,
                    "line_start": line_start,
                    "line_end": line_start,
                })

    return results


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
    """Detect dominant programming language in --repo.

    Globs *.go and *.py under the repo path, counts files per language,
    returns the dominant language if the difference is >= 2.

    Output: {"language": "go"} or {"error": "ambiguous: go=3 python=4"}
    """
    repo = pathlib.Path(args.repo).resolve()

    go_files = list(repo.rglob("*.go"))
    py_files = list(repo.rglob("*.py"))

    go_count = len(go_files)
    py_count = len(py_files)

    if go_count == 0 and py_count == 0:
        print(json.dumps({"error": "no supported source files found (*.go, *.py)"}))
        return

    if abs(go_count - py_count) < 2:
        print(json.dumps({"error": f"ambiguous: go={go_count} python={py_count}"}))
        return

    if go_count > py_count:
        print(json.dumps({"language": "go"}))
    else:
        print(json.dumps({"language": "python"}))


def cmd_pick(args: argparse.Namespace) -> None:
    """Pick a code snippet for --lang from --repo."""
    print(json.dumps({"error": "not implemented"}))


def cmd_update(args: argparse.Namespace) -> None:
    """Update progress: record seen constructs, optionally flag weak spots."""
    progress = load_progress(args.lang)
    new_constructs = [c.strip() for c in args.constructs.split(",") if c.strip()]

    # Dedup-append to seen_constructs
    seen = progress["seen_constructs"]
    for c in new_constructs:
        if c not in seen:
            seen.append(c)
    progress["seen_constructs"] = seen

    # Optionally add to weak_spots
    if args.weak:
        weak = progress["weak_spots"]
        for c in new_constructs:
            if c not in weak:
                weak.append(c)
        progress["weak_spots"] = weak

    progress["snippet_count"] = progress.get("snippet_count", 0) + 1
    progress["last_session"] = date.today().isoformat()

    save_progress(args.lang, progress, dry_run)


def cmd_summary(args: argparse.Namespace) -> None:
    """Print human-readable session summary for --lang."""
    progress = load_progress(args.lang)
    print(f"Language     : {progress['language']}")
    print(f"Level        : {progress['level']}")
    print(f"Snippets seen: {progress['snippet_count']}")
    print(f"Constructs   : {len(progress['seen_constructs'])} covered"
          f" — {progress['seen_constructs'] or '(none yet)'}")
    print(f"Weak spots   : {progress['weak_spots'] or '(none)'}")
    print(f"Last session : {progress['last_session'] or '(never)'}")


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
