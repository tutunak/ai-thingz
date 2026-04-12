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

import pytest

SCRIPT = str(
    pathlib.Path(__file__).parent.parent
    / "skills" / "code-learner" / "scripts" / "pick-snippet.py"
)
FIXTURES = pathlib.Path(__file__).parent / "fixtures"
PROGRESS_FIXTURE = FIXTURES / "progress" / "go.json"


def run(args: list, env: dict = None) -> subprocess.CompletedProcess:
    run_env = os.environ.copy()
    if env:
        run_env.update(env)
    return subprocess.run(
        [sys.executable, SCRIPT] + args,
        capture_output=True,
        text=True,
        env=run_env,
    )


def test_update_dry_run_no_file_written(tmp_path):
    """--test update prints would-write JSON and does NOT write the file.

    Redirects PROGRESS_DIR to tmp_path so the test is fully isolated from ~/.claude/.
    """
    unique_lang = "test-dry-run-xyz"
    expected_path = tmp_path / f"{unique_lang}.json"

    result = run(
        ["--test", "update", "--lang", unique_lang, "--constructs", "defer,goroutine"],
        env={"PICK_SNIPPET_PROGRESS_DIR": str(tmp_path)},
    )
    assert result.returncode == 0, f"exit {result.returncode}: {result.stderr}"
    assert "[dry-run]" in result.stdout, "expected [dry-run] in output"

    # Parse the JSON portion from the output
    lines = result.stdout.splitlines()
    json_lines = [l for l in lines if not l.startswith("[dry-run]")]
    data = json.loads("\n".join(json_lines))

    assert "defer" in data["seen_constructs"], "expected 'defer' in seen_constructs"
    assert "goroutine" in data["seen_constructs"], "expected 'goroutine' in seen_constructs"
    assert data["snippet_count"] == 1, f"expected snippet_count=1, got {data['snippet_count']}"

    # Verify no file was written
    assert not expected_path.exists(), f"dry_run should not create {expected_path}"


def test_update_weak_flag():
    """--test update --weak includes constructs in both seen and weak_spots.

    No PICK_SNIPPET_PROGRESS_DIR isolation needed: dry_run prevents any
    filesystem writes, so the real ~/.claude/ directory is never touched.
    """
    result = run(["--test", "update", "--lang", "go", "--constructs", "chan", "--weak"])
    assert result.returncode == 0, f"exit {result.returncode}: {result.stderr}"

    lines = result.stdout.splitlines()
    json_lines = [l for l in lines if not l.startswith("[dry-run]")]
    data = json.loads("\n".join(json_lines))

    assert "chan" in data["seen_constructs"], "expected 'chan' in seen_constructs"
    assert "chan" in data["weak_spots"], "expected 'chan' in weak_spots"


def test_summary_with_fixture_progress(tmp_path):
    """summary with a real progress fixture file prints correct stats.

    Redirects PROGRESS_DIR to tmp_path so the test never touches ~/.claude/.
    """
    tmp_lang = "test-fixture-task3"
    tmp_progress_file = tmp_path / f"{tmp_lang}.json"

    # Load fixture and adjust language field to match our tmp_lang
    with PROGRESS_FIXTURE.open("r") as fh:
        data = json.load(fh)
    data["language"] = tmp_lang
    with tmp_progress_file.open("w") as fh:
        json.dump(data, fh)

    result = run(
        ["summary", "--lang", tmp_lang],
        env={"PICK_SNIPPET_PROGRESS_DIR": str(tmp_path)},
    )
    assert result.returncode == 0, f"exit {result.returncode}: {result.stderr}"
    out = result.stdout
    assert "Snippets seen: 5" in out, "expected 'Snippets seen: 5' in summary output"
    assert "chan" in out, "expected 'chan' (weak spot) in summary output"
    assert "2026-04-10" in out, "expected last_session date in summary output"


def test_summary_dry_run_defaults():
    """--test summary with no existing file uses defaults and exits 0."""
    result = run(["--test", "summary", "--lang", "no-such-lang-xyz"])
    assert result.returncode == 0, f"exit {result.returncode}: {result.stderr}"
    assert "Snippets seen: 0" in result.stdout


def test_update_dedup():
    """Calling update twice with the same construct does not duplicate entries."""
    result = run(["--test", "update", "--lang", "go", "--constructs", "defer,defer,goroutine"])
    assert result.returncode == 0
    lines = result.stdout.splitlines()
    json_lines = [l for l in lines if not l.startswith("[dry-run]")]
    data = json.loads("\n".join(json_lines))
    # 'defer' should appear exactly once
    assert data["seen_constructs"].count("defer") == 1, "defer should be deduped"


if __name__ == "__main__":
    import pytest as _pytest
    _pytest.main([__file__, "-v"])
