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
  python3 pick-snippet.py update --lang go --constructs "chan" --weak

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
import subprocess
import sys
from datetime import date

# ---------------------------------------------------------------------------
# Module-level dry_run flag — set once from --test, threaded into every
# function that touches the filesystem.
# ---------------------------------------------------------------------------
dry_run: bool = False

# Maximum number of changed lines in a commit for it to be considered a
# "focused" commit worth picking a snippet from.
_MAX_COMMIT_CHANGED_LINES = 300

# ---------------------------------------------------------------------------
# Progress file location
# Can be overridden via PICK_SNIPPET_PROGRESS_DIR env var (useful in tests).
# ---------------------------------------------------------------------------
PROGRESS_DIR = pathlib.Path(
    os.environ.get("PICK_SNIPPET_PROGRESS_DIR", "")
) if os.environ.get("PICK_SNIPPET_PROGRESS_DIR") else pathlib.Path.home() / ".claude" / "code-learner"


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
    path = PROGRESS_DIR / f"{lang}.json"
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
    path = PROGRESS_DIR / f"{lang}.json"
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


# Go keyword patterns to detect in function/method bodies.
# Each entry is (construct_name, compiled_pattern).
# "goroutine" uses r'\bgo\s+func\b' to avoid matching import paths like "go.uber.org/...".
# "interface" is intentionally absent here — it is already captured by _RE_GO_TYPE.
_GO_KEYWORDS = [
    ("defer", re.compile(r'\bdefer\b')),
    ("goroutine", re.compile(r'\bgo\s+func\b')),
    ("chan", re.compile(r'\bchan\b')),
    ("select", re.compile(r'\bselect\b')),
]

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

    Only terminates after at least one opening brace has been seen, so that
    multi-line parameter lists (where the declaration line has no '{') are
    handled correctly.
    """
    depth = 0
    brace_seen = False
    for i in range(start_idx, len(lines)):
        opens = lines[i].count("{")
        closes = lines[i].count("}")
        depth += opens - closes
        if opens > 0:
            brace_seen = True
        if brace_seen and depth <= 0:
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
    for kw_name, kw_pattern in _GO_KEYWORDS:
        m = kw_pattern.search(source)
        if m:
            line_start = _line_of(m.start())
            results.append({
                "name": kw_name,
                "kind": "keyword",
                "signature": m.group(0),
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
    detect_parser.set_defaults(func=cmd_detect)

    # --- pick ---
    pick_parser = subparsers.add_parser(
        "pick",
        help="Pick a code snippet for the given language.",
    )
    pick_parser.add_argument("--lang", required=True, metavar="LANG",
                             help="Language: 'go' or 'python'.")
    pick_parser.add_argument("--repo", required=True, metavar="PATH",
                             help="Path to the repository root.")
    pick_parser.set_defaults(func=cmd_pick)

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
    update_parser.set_defaults(func=cmd_update)

    # --- summary ---
    summary_parser = subparsers.add_parser(
        "summary",
        help="Print human-readable session stats.",
    )
    summary_parser.add_argument("--lang", required=True, metavar="LANG")
    summary_parser.set_defaults(func=cmd_summary)

    return parser


# ---------------------------------------------------------------------------
# Subcommand implementations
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

    # Ambiguous only when BOTH languages have files and the difference is small
    if go_count > 0 and py_count > 0 and abs(go_count - py_count) < 2:
        print(json.dumps({"error": f"ambiguous: go={go_count} python={py_count}"}))
        return

    if go_count > py_count:
        print(json.dumps({"language": "go"}))
    else:
        print(json.dumps({"language": "python"}))


def _run_git(cmd: list, cwd: str) -> tuple:
    """Run a git command; return (stdout, returncode)."""
    try:
        result = subprocess.run(
            cmd,
            cwd=cwd,
            capture_output=True,
            text=True,
        )
        return result.stdout, result.returncode
    except FileNotFoundError:
        return "", 1


def _parse_numstat(numstat_output: str, lang: str) -> list:
    """Parse `git show --numstat` output; return list of (added, deleted, filename).

    Only includes files matching the requested language extension.
    """
    ext = ".py" if lang == "python" else f".{lang}"
    entries = []
    for line in numstat_output.splitlines():
        parts = line.split("\t")
        if len(parts) != 3:
            continue
        added_str, deleted_str, fname = parts
        # Skip binary files (shown as "-")
        if added_str == "-" or deleted_str == "-":
            continue
        try:
            added = int(added_str)
            deleted = int(deleted_str)
        except ValueError:
            continue
        if not fname.endswith(ext):
            continue
        entries.append((added, deleted, fname))
    return entries


def _parse_diff_hunks(diff_text: str) -> list:
    """Parse @@ hunk headers from a unified diff.

    Returns list of (start_line, count) tuples for the *new* file side (+).
    """
    hunks = []
    for line in diff_text.splitlines():
        m = re.match(r'^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@', line)
        if m:
            start = int(m.group(1))
            count = int(m.group(2)) if m.group(2) is not None else 1
            hunks.append((start, count))
    return hunks


def _constructs_touched_by_hunks(constructs: list, hunks: list) -> list:
    """Return constructs whose line range overlaps any hunk."""
    touched = []
    for c in constructs:
        c_start = c.get("line_start", 0)
        c_end = c.get("line_end", c_start)
        for hunk_start, hunk_count in hunks:
            hunk_end = hunk_start + max(hunk_count - 1, 0)
            if c_start <= hunk_end and c_end >= hunk_start:
                touched.append(c)
                break
    return touched


def _filter_constructs(constructs: list, seen_constructs: list) -> list:
    """Remove constructs whose name appears in seen_constructs."""
    seen_set = set(seen_constructs)
    return [c for c in constructs if c["name"] not in seen_set]


def _snippet_from_construct(construct: dict, file_content: str, filepath: str) -> dict:
    """Build the output snippet dict from a construct entry.

    Returns {file, lines, code, constructs[]} where constructs strips line fields.
    """
    lines = file_content.splitlines()
    line_start = construct.get("line_start", 1)
    line_end = construct.get("line_end", line_start)
    # Clamp to file bounds
    line_start = max(1, line_start)
    line_end = min(len(lines), line_end)
    code_lines = lines[line_start - 1:line_end]
    code = "\n".join(code_lines)
    return {
        "file": filepath,
        "lines": f"{line_start}-{line_end}",
        "code": code,
        # constructs[] filled by caller
        "constructs": [],
    }


def _strip_line_fields(constructs: list) -> list:
    """Return constructs with only name/kind/signature (drop line_start/line_end)."""
    return [
        {"name": c["name"], "kind": c["kind"], "signature": c["signature"]}
        for c in constructs
    ]


_DETECTORS = {
    "python": detect_constructs_python,
    "go": detect_constructs_go,
}


def _git_strategy(repo: pathlib.Path, lang: str) -> list:
    """Attempt git strategy; return list of candidate snippet dicts (with constructs).

    Each candidate: {file, lines, code, constructs[], _all_constructs (internal)}
    Returns empty list if git strategy not applicable.
    """
    shas_out, rc = _run_git(["git", "log", "--format=%H", "-n", "20"], cwd=str(repo))
    if rc != 0:
        return []
    shas = [s.strip() for s in shas_out.splitlines() if s.strip()]
    if len(shas) < 3:
        return []

    candidates = []

    for sha in shas:
        # Get numstat for this commit
        numstat_out, rc = _run_git(["git", "show", "--numstat", sha], cwd=str(repo))
        if rc != 0:
            continue
        file_entries = _parse_numstat(numstat_out, lang)
        if not file_entries:
            continue
        # Skip commit if any file has too many changed lines
        skip = False
        for added, deleted, _ in file_entries:
            if added + deleted > _MAX_COMMIT_CHANGED_LINES:
                skip = True
                break
        if skip:
            continue

        # Get the full diff for hunk line numbers
        diff_out, rc = _run_git(["git", "show", sha], cwd=str(repo))
        if rc != 0:
            continue

        for added, deleted, fname in file_entries:
            # Get full file content at this revision
            content_out, rc = _run_git(["git", "show", f"{sha}:{fname}"], cwd=str(repo))
            if rc != 0:
                continue
            constructs = _DETECTORS.get(lang, lambda s, f: [])(content_out, fname)
            if not constructs:
                continue
            # Extract hunk line numbers for this file from the diff
            # Split diff by file sections to get per-file hunks
            file_diff_section = ""
            in_section = False
            for line in diff_out.splitlines():
                if line.startswith("diff --git"):
                    # Parse "diff --git a/PATH b/PATH" and match full path exactly
                    parts = line.split()
                    # parts[2] is "a/PATH", parts[3] is "b/PATH"
                    in_section = (
                        len(parts) >= 4
                        and (parts[2] == f"a/{fname}" or parts[3] == f"b/{fname}")
                    )
                if in_section:
                    file_diff_section += line + "\n"
            hunks = _parse_diff_hunks(file_diff_section)
            # Find constructs touched by the diff hunks
            touched = _constructs_touched_by_hunks(constructs, hunks) if hunks else constructs
            if not touched:
                touched = constructs
            for c in touched:
                snippet = _snippet_from_construct(c, content_out, fname)
                snippet["_all_constructs"] = constructs
                snippet["_anchor_construct"] = c
                candidates.append(snippet)

    return candidates


def _fallback_strategy(repo: pathlib.Path, lang: str) -> list:
    """Fallback: glob all .<lang> files and collect all construct entries.

    Returns list of candidate snippet dicts.
    """
    repo_path = repo
    ext = "*.py" if lang == "python" else f"*.{lang}"
    candidates = []
    for fpath in repo_path.rglob(ext):
        try:
            source = fpath.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        try:
            rel_path = str(fpath.relative_to(repo_path))
        except ValueError:
            # Symlink points outside repo — use the absolute path as fallback
            rel_path = str(fpath)
        constructs = _DETECTORS.get(lang, lambda s, f: [])(source, rel_path)
        for c in constructs:
            snippet = _snippet_from_construct(c, source, rel_path)
            snippet["_all_constructs"] = constructs
            snippet["_anchor_construct"] = c
            candidates.append(snippet)
    return candidates


def _pick_snippet(repo: pathlib.Path, lang: str, progress: dict, force_fallback: bool = False) -> tuple:
    """Core snippet selection logic: git strategy → fallback → filter → pick.

    Returns (snippet_dict, reset_happened) where snippet_dict is
    {file, lines, code, constructs[]} and reset_happened is True only when
    seen_constructs was explicitly cleared due to all constructs being seen.
    Raises RuntimeError if no snippets can be found.
    """
    import random

    seen = list(progress.get("seen_constructs", []))
    weak_spots = list(progress.get("weak_spots", []))

    candidates = _git_strategy(repo, lang) if not force_fallback else []
    if not candidates:
        candidates = _fallback_strategy(repo, lang)
    if not candidates:
        raise RuntimeError(f"No source files or constructs found for lang={lang} in {repo}")

    # Filter out seen constructs (by anchor construct name)
    def _unseen(cands, seen_set):
        return [c for c in cands if c["_anchor_construct"]["name"] not in seen_set]

    seen_set = set(seen)
    filtered = _unseen(candidates, seen_set)

    reset_happened = False

    if not filtered:
        # All constructs seen — try weak-spot reinforcement first
        if weak_spots:
            weak_set = set(weak_spots)
            weak_candidates = [
                c for c in candidates
                if any(con["name"] in weak_set for con in c["_all_constructs"])
            ]
            if weak_candidates:
                filtered = weak_candidates
            else:
                # No weak-spot match — clear seen and restart
                progress["seen_constructs"] = []
                reset_happened = True
                filtered = candidates
        else:
            # No weak spots — clear seen and restart
            progress["seen_constructs"] = []
            reset_happened = True
            filtered = candidates

    chosen = random.choice(filtered)

    # Build the output constructs list from _all_constructs (stripped)
    output_constructs = _strip_line_fields(chosen["_all_constructs"])

    return {
        "file": chosen["file"],
        "lines": chosen["lines"],
        "code": chosen["code"],
        "constructs": output_constructs,
    }, reset_happened


def cmd_pick(args: argparse.Namespace) -> None:
    """Pick a code snippet for --lang from --repo."""
    repo: pathlib.Path = pathlib.Path(args.repo).resolve()
    lang = args.lang.lower()

    if lang not in ("python", "go"):
        print(json.dumps({"error": f"unsupported language: {lang}; use 'python' or 'go'"}))
        return

    progress = _default_progress(lang) if dry_run else load_progress(lang)

    try:
        # In dry-run mode, force_fallback=True skips git so tests work on fixture dirs.
        result, reset_happened = _pick_snippet(repo, lang, progress, force_fallback=dry_run)
    except RuntimeError as exc:
        print(json.dumps({"error": str(exc)}))
        return

    # Only persist a reset when _pick_snippet explicitly cleared seen_constructs.
    # This avoids spurious writes on first-ever pick where seen_constructs is also [].
    if not dry_run and reset_happened:
        save_progress(lang, progress, dry_run=False)

    print(json.dumps(result, indent=2))


def cmd_update(args: argparse.Namespace) -> None:
    """Update progress: record seen constructs, optionally flag weak spots."""
    progress = _default_progress(args.lang) if dry_run else load_progress(args.lang)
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
    progress = _default_progress(args.lang) if dry_run else load_progress(args.lang)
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


def main() -> None:
    global dry_run

    parser = build_parser()
    args = parser.parse_args()

    dry_run = args.test
    args.func(args)


if __name__ == "__main__":
    main()
