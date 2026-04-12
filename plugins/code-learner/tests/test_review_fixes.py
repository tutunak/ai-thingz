#!/usr/bin/env python3
"""Tests added during code review phase 1 and iteration 2.

All tests use --test / dry_run mode so no files are written to ~/.claude/.
"""

import json
import pathlib
import subprocess
import sys
import tempfile

import pytest

SCRIPT = str(
    pathlib.Path(__file__).parent.parent
    / "skills" / "code-learner" / "scripts" / "pick-snippet.py"
)
FIXTURES = pathlib.Path(__file__).parent / "fixtures"


def run(args: list) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, SCRIPT] + args,
        capture_output=True,
        text=True,
    )


# ---------------------------------------------------------------------------
# T1: detect_constructs_python against sample.py
# ---------------------------------------------------------------------------

def test_detect_constructs_python_sample():
    """detect_constructs_python on fixtures/sample.py returns ≥2 entries with correct names."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("pick_snippet", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    sample_py = FIXTURES / "sample.py"
    source = sample_py.read_text(encoding="utf-8")
    results = mod.detect_constructs_python(source, str(sample_py))

    assert len(results) >= 2, f"expected ≥2 constructs, got {len(results)}"
    names = {r["name"] for r in results}
    assert "greet" in names, f"expected 'greet' in {names}"
    assert "DataProcessor" in names, f"expected 'DataProcessor' in {names}"

    kinds = {r["kind"] for r in results}
    assert "function" in kinds, f"expected 'function' kind in {kinds}"
    assert "class" in kinds, f"expected 'class' kind in {kinds}"

    # Verify line ranges are present and sensible
    for r in results:
        assert r["line_start"] >= 1, f"line_start < 1 for {r['name']}"
        assert r["line_end"] >= r["line_start"], f"line_end < line_start for {r['name']}"


# ---------------------------------------------------------------------------
# T2: detect_constructs_go against sample.go
# ---------------------------------------------------------------------------

def test_detect_constructs_go_sample():
    """detect_constructs_go on fixtures/sample.go returns ≥3 entries including keyword constructs."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("pick_snippet", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    sample_go = FIXTURES / "sample.go"
    source = sample_go.read_text(encoding="utf-8")
    results = mod.detect_constructs_go(source, str(sample_go))

    assert len(results) >= 3, f"expected ≥3 constructs, got {len(results)}: {results}"
    names = {r["name"] for r in results}

    # Must have keyword constructs
    assert "defer" in names, f"expected 'defer' keyword construct in {names}"
    assert "goroutine" in names, f"expected 'goroutine' keyword construct in {names}"

    # Must have function/method entries
    func_kinds = {r["name"] for r in results if r["kind"] in ("function", "method")}
    assert func_kinds, f"expected at least one function/method construct, got {results}"

    # 'go' (bare word) must NOT appear — it was replaced by 'goroutine'
    assert "go" not in names, (
        f"'go' should not appear as a construct name (use 'goroutine'); found in {names}"
    )

    # 'interface' must NOT appear as a standalone keyword (it's captured by type detection)
    keyword_names = {r["name"] for r in results if r["kind"] == "keyword"}
    assert "interface" not in keyword_names, (
        f"'interface' should not appear as a keyword (already captured by type); "
        f"keyword constructs: {keyword_names}"
    )


# ---------------------------------------------------------------------------
# T3: cmd_detect against fixtures/go-repo
# ---------------------------------------------------------------------------

def test_cmd_detect_go_repo():
    """cmd_detect against fixtures/go-repo returns {\"language\": \"go\"}."""
    result = run(["--test", "detect", "--repo", str(FIXTURES / "go-repo")])
    assert result.returncode == 0, f"exit {result.returncode}: {result.stderr}"
    data = json.loads(result.stdout.strip())
    assert data == {"language": "go"}, f"expected {{\"language\": \"go\"}}, got {data}"


# ---------------------------------------------------------------------------
# T2 (new): cmd_detect error paths
# ---------------------------------------------------------------------------

def test_cmd_detect_empty_directory(tmp_path):
    """cmd_detect on an empty directory returns error 'no supported source files found'."""
    result = run(["--test", "detect", "--repo", str(tmp_path)])
    assert result.returncode == 0, f"exit {result.returncode}: {result.stderr}"
    data = json.loads(result.stdout.strip())
    assert "error" in data, f"expected error key, got {data}"
    assert "no supported source files found" in data["error"], (
        f"expected 'no supported source files found' in error, got: {data['error']}"
    )


def test_cmd_detect_ambiguous(tmp_path):
    """cmd_detect with equal go and python files returns ambiguous error."""
    # Create 2 go files and 2 python files
    (tmp_path / "a.go").write_text("package main\n")
    (tmp_path / "b.go").write_text("package main\n")
    (tmp_path / "a.py").write_text("x = 1\n")
    (tmp_path / "b.py").write_text("x = 1\n")

    result = run(["--test", "detect", "--repo", str(tmp_path)])
    assert result.returncode == 0, f"exit {result.returncode}: {result.stderr}"
    data = json.loads(result.stdout.strip())
    assert "error" in data, f"expected error key, got {data}"
    assert "ambiguous" in data["error"], (
        f"expected 'ambiguous' in error, got: {data['error']}"
    )
    assert "go=2" in data["error"], f"expected 'go=2' in error, got: {data['error']}"
    assert "python=2" in data["error"], f"expected 'python=2' in error, got: {data['error']}"


# ---------------------------------------------------------------------------
# T3 (new): cmd_pick --test --lang go
# ---------------------------------------------------------------------------

def test_cmd_pick_dry_run_go():
    """cmd_pick --test --lang go --repo fixtures returns valid JSON with non-empty constructs."""
    result = run(["--test", "pick", "--lang", "go", "--repo", str(FIXTURES)])
    assert result.returncode == 0, f"exit {result.returncode}: {result.stderr}"
    data = json.loads(result.stdout.strip())

    assert "file" in data, f"missing 'file' key in {data}"
    assert "lines" in data, f"missing 'lines' key in {data}"
    assert "code" in data, f"missing 'code' key in {data}"
    assert "constructs" in data, f"missing 'constructs' key in {data}"
    assert len(data["constructs"]) > 0, "expected non-empty constructs list"

    for c in data["constructs"]:
        assert "name" in c, f"construct missing 'name': {c}"
        assert "kind" in c, f"construct missing 'kind': {c}"
        assert "signature" in c, f"construct missing 'signature': {c}"


# ---------------------------------------------------------------------------
# T4 (new): load_progress with corrupt JSON
# ---------------------------------------------------------------------------

def test_load_progress_corrupt_json(tmp_path):
    """load_progress returns defaults without raising on corrupt JSON file."""
    import importlib.util
    import os

    # Set env so PROGRESS_DIR points to tmp_path
    old_env = os.environ.get("PICK_SNIPPET_PROGRESS_DIR")
    os.environ["PICK_SNIPPET_PROGRESS_DIR"] = str(tmp_path)
    try:
        # Write corrupt JSON
        corrupt_file = tmp_path / "go.json"
        corrupt_file.write_text("{this is not valid json!!!")

        spec = importlib.util.spec_from_file_location("pick_snippet", SCRIPT)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

        # Patch PROGRESS_DIR in the loaded module
        mod.PROGRESS_DIR = tmp_path

        result = mod.load_progress("go")
        defaults = mod._default_progress("go")
        assert result == defaults, (
            f"expected defaults on corrupt JSON, got {result}"
        )
    finally:
        if old_env is None:
            os.environ.pop("PICK_SNIPPET_PROGRESS_DIR", None)
        else:
            os.environ["PICK_SNIPPET_PROGRESS_DIR"] = old_env


# ---------------------------------------------------------------------------
# T6: cmd_pick --test --lang python --repo fixtures
# ---------------------------------------------------------------------------

def test_cmd_pick_dry_run_python():
    """cmd_pick --test --lang python --repo fixtures returns valid JSON with non-empty constructs."""
    result = run(["--test", "pick", "--lang", "python", "--repo", str(FIXTURES)])
    assert result.returncode == 0, f"exit {result.returncode}: {result.stderr}"
    data = json.loads(result.stdout.strip())

    assert "file" in data, f"missing 'file' key in {data}"
    assert "lines" in data, f"missing 'lines' key in {data}"
    assert "code" in data, f"missing 'code' key in {data}"
    assert "constructs" in data, f"missing 'constructs' key in {data}"
    assert len(data["constructs"]) > 0, "expected non-empty constructs list"

    for c in data["constructs"]:
        assert "name" in c, f"construct missing 'name': {c}"
        assert "kind" in c, f"construct missing 'kind': {c}"
        assert "signature" in c, f"construct missing 'signature': {c}"


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import pytest as _pytest
    _pytest.main([__file__, "-v"])
