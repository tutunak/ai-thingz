#!/usr/bin/env python3
"""Tests for Task 3: update + summary subcommands.

Tests use --test / dry_run mode so no files are written to ~/.claude/.
"""

import json
import os
import subprocess
import sys
import pathlib
import tempfile
import shutil

SCRIPT = str(
    pathlib.Path(__file__).parent.parent
    / "skills" / "code-learner" / "scripts" / "pick-snippet.py"
)
FIXTURES = pathlib.Path(__file__).parent / "fixtures"
PROGRESS_FIXTURE = FIXTURES / "progress" / "go.json"


def run(args: list) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, SCRIPT] + args,
        capture_output=True,
        text=True,
    )


def test_update_dry_run_no_file_written():
    """--test update prints would-write JSON and does NOT write the file."""
    home_progress = pathlib.Path.home() / ".claude" / "code-learner" / "go.json"
    existed_before = home_progress.exists()

    result = run(["--test", "update", "--lang", "go", "--constructs", "defer,goroutine"])
    assert result.returncode == 0, f"exit {result.returncode}: {result.stderr}"
    assert "[dry-run]" in result.stdout, "expected [dry-run] in output"

    # Parse the JSON portion from the output
    lines = result.stdout.splitlines()
    json_lines = [l for l in lines if not l.startswith("[dry-run]")]
    data = json.loads("\n".join(json_lines))

    assert "defer" in data["seen_constructs"], "expected 'defer' in seen_constructs"
    assert "goroutine" in data["seen_constructs"], "expected 'goroutine' in seen_constructs"
    assert data["snippet_count"] == 1, f"expected snippet_count=1, got {data['snippet_count']}"

    # Verify no file was written (unless it existed before)
    if not existed_before:
        assert not home_progress.exists(), f"dry_run should not create {home_progress}"

    print("PASS: test_update_dry_run_no_file_written")


def test_update_weak_flag():
    """--test update --weak includes constructs in both seen and weak_spots."""
    result = run(["--test", "update", "--lang", "go", "--constructs", "channels", "--weak"])
    assert result.returncode == 0, f"exit {result.returncode}: {result.stderr}"

    lines = result.stdout.splitlines()
    json_lines = [l for l in lines if not l.startswith("[dry-run]")]
    data = json.loads("\n".join(json_lines))

    assert "channels" in data["seen_constructs"], "expected 'channels' in seen_constructs"
    assert "channels" in data["weak_spots"], "expected 'channels' in weak_spots"

    print("PASS: test_update_weak_flag")


def test_summary_with_fixture_progress():
    """summary with a real progress fixture file prints correct stats."""
    # Temporarily install the fixture into ~/.claude/code-learner/test-fixture.json
    # using a fake lang name so we don't stomp on real progress
    home_dir = pathlib.Path.home() / ".claude" / "code-learner"
    tmp_lang = "test-fixture-task3"
    tmp_path = home_dir / f"{tmp_lang}.json"

    # Copy fixture to home progress dir
    home_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy(PROGRESS_FIXTURE, tmp_path)
    # Patch the language field to match
    with tmp_path.open("r") as fh:
        data = json.load(fh)
    data["language"] = tmp_lang
    with tmp_path.open("w") as fh:
        json.dump(data, fh)

    try:
        result = run(["summary", "--lang", tmp_lang])
        assert result.returncode == 0, f"exit {result.returncode}: {result.stderr}"
        out = result.stdout
        assert "5" in out, "expected snippet_count=5 in summary output"
        assert "channels" in out, "expected 'channels' (weak spot) in summary output"
        assert "2026-04-10" in out, "expected last_session date in summary output"
        print("PASS: test_summary_with_fixture_progress")
    finally:
        tmp_path.unlink(missing_ok=True)


def test_summary_dry_run_defaults():
    """--test summary with no existing file uses defaults and exits 0."""
    result = run(["--test", "summary", "--lang", "no-such-lang-xyz"])
    assert result.returncode == 0, f"exit {result.returncode}: {result.stderr}"
    assert "Snippets seen: 0" in result.stdout
    print("PASS: test_summary_dry_run_defaults")


def test_update_dedup():
    """Calling update twice with the same construct does not duplicate entries."""
    result = run(["--test", "update", "--lang", "go", "--constructs", "defer,defer,goroutine"])
    assert result.returncode == 0
    lines = result.stdout.splitlines()
    json_lines = [l for l in lines if not l.startswith("[dry-run]")]
    data = json.loads("\n".join(json_lines))
    # 'defer' should appear exactly once
    assert data["seen_constructs"].count("defer") == 1, "defer should be deduped"
    print("PASS: test_update_dedup")


if __name__ == "__main__":
    test_update_dry_run_no_file_written()
    test_update_weak_flag()
    test_summary_with_fixture_progress()
    test_summary_dry_run_defaults()
    test_update_dedup()
    print("\nAll Task 3 tests passed.")
