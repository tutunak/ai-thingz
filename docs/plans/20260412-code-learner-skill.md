# Code Learner Skill

## Overview

Interactive Claude Code skill that teaches programming by drilling code from the user's own repo.
The skill picks snippets from recent commits or the codebase, asks the user to explain behavior,
evaluates answers against a construct checklist, and uses Socratic follow-ups to deepen understanding.
Progress is persisted across sessions in `~/.claude/code-learner/<lang>.json`.

**Success criteria:**
- `/code-learner go` starts a session in a Go repo, shows a real snippet from that repo
- User explains the snippet; skill identifies missed constructs and follows up
- Struggling → skill explains, shows inline example, shows other usages in repo, gives URL + search query
- `~/.claude/code-learner/go.json` is created and updated with seen constructs and weak spots
- Session ends with a summary; re-running continues from where the user left off

## Context (from discovery)

- **Repo**: `/home/dk/projects/my/cc/my/ai-thingz` (empty, greenfield)
- **Reference conventions**: `/home/dk/projects/my/cc/external/cc-thingz` plugin structure
- **No existing files** to modify — pure creation task

## Development Approach

- **Testing approach**: Regular (code first, then `--test` mode + acceptance fixture)
- Complete each task fully before moving to next — tests must pass before proceeding
- Script has `--test` dry-run mode as a **first-class concern**: all filesystem writes gated behind a `dry_run` flag threaded through every function from the start (not bolted on at the end)
- No external Python dependencies — stdlib only: `os`, `json`, `subprocess`, `pathlib`, `re`, `sys`, `argparse`, `ast` (Python AST for Python-language support)
- **Scope reduction (YAGNI)**: v1 supports Python via `ast` module (accurate) + Go via regex (pragmatic). JS/TS and Rust added later if needed.

## Technical Details

### Progress file schema

Path: `~/.claude/code-learner/<lang>.json`

```json
{
  "language": "go",
  "level": "mechanics",
  "seen_constructs": ["defer", "goroutine"],
  "weak_spots": ["channels"],
  "snippet_count": 7,
  "last_session": "2026-04-12"
}
```

Note: `snippet_count` counts snippets shown (increments once per `update` call where today's date differs from `last_session` → no, simpler: increments every `update` call). `last_session` updated to today on every `update`.

### Construct JSON shape (output of `pick`)

```json
{
  "file": "cmd/server.go",
  "lines": "40-65",
  "code": "func handleRequest(...) {\n    defer ...\n}",
  "constructs": [
    {"name": "handleRequest", "kind": "function", "signature": "func handleRequest(w http.ResponseWriter, r *http.Request)"},
    {"name": "defer", "kind": "keyword", "signature": "defer cleanup()"}
  ]
}
```

SKILL.md uses `kind` + `name` for targeted follow-up questions (not string matching on user answer).

### Snippet selection algorithm

1. Read progress JSON (create defaults if missing)
2. **Git strategy** (if applicable):
   - Run `git log --format=%H -n 20` to get up to 20 commit SHAs
   - If <3 commits → skip to fallback
   - For each candidate commit: run `git show --numstat <sha>`, sum changed lines per file
   - If any file in commit has >300 changed lines → skip that commit
   - For a qualifying commit: run `git show <sha> -- <file>` to get full file content at that revision
   - Run construct-detection on full file; use `git show <sha>` diff hunk `@@ ... @@` line numbers to find which constructs were touched
   - Return snippet of the enclosing function body (not just the diff hunk)
3. **Fallback** (no qualifying commits or <3 commits):
   - Glob all `.<lang>` files in repo (`.py`, `.go`)
   - Run construct-detection, collect all top-level function/method entries
4. **Filter**: remove constructs whose `name` already appears in `seen_constructs`
5. **If all constructs seen**:
   - Pick a construct from `weak_spots` first (temporarily exclude it from the seen filter)
   - If no weak spots remain or none match available snippets → clear `seen_constructs`, run from step 2
6. Pick one snippet randomly from filtered candidates, output JSON

### Weak-spot reinforcement semantics

When all constructs are seen: build candidate list where ANY construct in `weak_spots` appears in the snippet's `constructs[].name`. If candidates exist, pick from those. Otherwise clear `seen_constructs` and restart.

### Language auto-detection

`pick-snippet.py detect --repo <path>` globs source files and returns the dominant language by file count:
- `*.go` → `go`
- `*.py` → `python`
- Returns JSON: `{"language": "go"}` or error if ambiguous/unknown

### Construct detection per language

**Python** — use `ast.parse()` on file content:
- Collect `ast.FunctionDef`, `ast.AsyncFunctionDef`, `ast.ClassDef` nodes at module level
- Extract name, line range, and a construct entry `{"name": ..., "kind": "function"|"class", "signature": ...}`

**Go** — regex on source (documented limitations):
- Top-level functions: `^func\s+(\w+)\s*\(` and method receivers: `^func\s+\([^)]+\)\s*(\w+)\s*\(`
- Top-level types: `^type\s+(\w+)\s+(struct|interface)`
- Constructs also include keywords detected in body: `\bdefer\b`, `\bgo\b` (goroutine), `\bchan\b`, `\bselect\b`, `\binterface\b`
- Known gap: generics, embedded structs not handled

### plugin.json fields (cc-thingz convention)

```json
{
  "name": "code-learner",
  "version": "1.0.0",
  "description": "...",
  "author": "tutunak",
  "homepage": "",
  "repository": "",
  "license": "MIT"
}
```

No `skills` field — skills are auto-discovered from `skills/*/SKILL.md`.

---

## What Goes Where

- **Implementation Steps**: all new files created in this repo
- **Post-Completion**: manual install + end-to-end smoke test in a real repo

---

## Implementation Steps

### Task 1: Plugin scaffold + plugin.json

**Files:**
- Create: `plugins/code-learner/.claude-plugin/plugin.json`

- [x] create directory structure: `plugins/code-learner/.claude-plugin/`, `plugins/code-learner/skills/code-learner/scripts/`
- [x] create `plugin.json` with fields: `name`, `version`, `description`, `author`, `homepage`, `repository`, `license` (no `skills` field — auto-discovered)
- [x] write tests: `python3 -m json.tool plugins/code-learner/.claude-plugin/plugin.json` exits 0
- [x] run tests — must pass before task 2

---

### Task 2a: pick-snippet.py scaffold + argparse + `--test` dry-run

**Files:**
- Create: `plugins/code-learner/skills/code-learner/scripts/pick-snippet.py`

- [x] add shebang `#!/usr/bin/env python3` and module docstring with full usage examples for all subcommands
- [x] implement `argparse` top-level parser with `--test` flag (dry-run mode)
- [x] add subcommand parsers: `detect`, `pick`, `update`, `summary` (stubs that print "not implemented" for now)
- [x] define `dry_run: bool` as a module-level flag set from `--test`, passed into every function that touches filesystem
- [x] write tests: run `python3 pick-snippet.py --test detect --repo .` → exits 0, prints stub or JSON without writing files
- [x] write tests: run `python3 pick-snippet.py --help` → exits 0
- [x] run `python3 -m py_compile` — must pass before task 2b

---

### Task 2b: Progress file I/O (`load_progress`, `save_progress`)

**Files:**
- Modify: `plugins/code-learner/skills/code-learner/scripts/pick-snippet.py`

- [x] implement `load_progress(lang: str) -> dict` — reads `~/.claude/code-learner/<lang>.json`, returns defaults dict if file missing
  - defaults: `{"language": lang, "level": "mechanics", "seen_constructs": [], "weak_spots": [], "snippet_count": 0, "last_session": ""}`
- [x] implement `save_progress(lang: str, data: dict, dry_run: bool)` — writes JSON to `~/.claude/code-learner/<lang>.json`; if `dry_run=True`, prints what would be written and skips write
- [x] write tests: call `load_progress` on nonexistent lang in `--test` mode → returns defaults dict, no file created
- [x] write tests: call `save_progress` with `dry_run=True` → prints to stdout, no file at `~/.claude/code-learner/test-lang.json`
- [x] run tests — must pass before task 2c

---

### Task 2c: Construct detection (Python via ast, Go via regex)

**Files:**
- Modify: `plugins/code-learner/skills/code-learner/scripts/pick-snippet.py`

- [x] implement `detect_constructs_python(source: str, filepath: str) -> list[dict]` using `ast.parse()`
  - collect `FunctionDef`, `AsyncFunctionDef`, `ClassDef` at module level
  - each entry: `{"name": ..., "kind": "function"|"async_function"|"class", "signature": ..., "line_start": int, "line_end": int}`
- [x] implement `detect_constructs_go(source: str, filepath: str) -> list[dict]`
  - top-level functions and method receivers via regex (patterns documented in Technical Details)
  - keyword constructs (`defer`, `go`, `chan`, `select`, `interface`) detected in function bodies
  - each entry: `{"name": ..., "kind": "function"|"method"|"type"|"keyword", "signature": ..., "line_start": int, "line_end": int}`
- [x] create `tests/fixtures/sample.py` — small Python file with function, async function, class
- [x] create `tests/fixtures/sample.go` — small Go file with func, method, defer, goroutine
- [x] write tests: `detect_constructs_python` on `sample.py` → returns ≥2 entries with correct names and line ranges
- [x] write tests: `detect_constructs_go` on `sample.go` → returns ≥3 entries including keyword constructs
- [x] run tests — must pass before task 2d

---

### Task 2d: Language auto-detect (`detect` subcommand)

**Files:**
- Modify: `plugins/code-learner/skills/code-learner/scripts/pick-snippet.py`

- [x] implement `detect` subcommand: glob `*.go` and `*.py` under `--repo`, count files per language, return dominant
- [x] output JSON: `{"language": "go"}` or `{"error": "ambiguous: go=3 python=4"}` if difference <2
- [x] write tests: run `python3 pick-snippet.py --test detect --repo tests/fixtures/go-repo` → `{"language": "go"}`
- [x] create minimal fixture: `tests/fixtures/go-repo/main.go` (3 lines, valid Go function)
- [x] run tests — must pass before task 2e

---

### Task 2e: Snippet extraction (`pick` subcommand — git strategy + fallback)

**Files:**
- Modify: `plugins/code-learner/skills/code-learner/scripts/pick-snippet.py`

- [ ] implement git strategy:
  - `git log --format=%H -n 20` to get SHAs; skip if <3 results
  - `git show --numstat <sha>` per commit; skip commit if any file has >300 changed lines
  - `git show <sha> -- <file>` to get full file content at that revision
  - run construct-detection on content; use diff `@@` hunk line numbers to find touched constructs
  - return enclosing function body (full construct entry lines, not just hunk)
- [ ] implement fallback strategy: glob all `.<lang>` files, run construct-detection on each, collect all entries
- [ ] implement filter + weak-spot + reset logic (see Technical Details: Snippet selection algorithm, steps 4-6)
- [ ] implement `pick` subcommand: assemble final JSON output `{file, lines, code, constructs[]}` (constructs is list of `{name, kind, signature}` — no line fields in output)
- [ ] write tests (--test mode, no git): `python3 pick-snippet.py --test pick --lang python --repo tests/fixtures` → valid JSON with non-empty `constructs`
- [ ] write tests: after calling with a construct name, verify filter excludes it (simulate via progress fixture)
- [ ] run tests — must pass before task 3

---

### Task 3: `update` + `summary` subcommands

**Files:**
- Modify: `plugins/code-learner/skills/code-learner/scripts/pick-snippet.py`

- [ ] implement `update` subcommand:
  - args: `--lang <lang>`, `--constructs "a,b,c"`, optional `--weak`
  - appends to `seen_constructs` (dedup); if `--weak`, also appends to `weak_spots` (dedup)
  - increments `snippet_count`; sets `last_session` to today's date
  - calls `save_progress` (respects `dry_run`)
- [ ] implement `summary` subcommand:
  - args: `--lang <lang>`
  - prints human-readable stats: snippets seen, constructs covered (count), weak spots (list), last session date
- [ ] write tests: `python3 pick-snippet.py --test update --lang go --constructs "defer,goroutine"` → prints would-write JSON, no file written
- [ ] write tests: `python3 pick-snippet.py --test update --lang go --constructs "channels" --weak` → output includes "channels" in both seen and weak lists
- [ ] write tests: `python3 pick-snippet.py --test summary --lang go` → prints stats (using fixture progress file)
- [ ] run tests — must pass before task 4

---

### Task 4: SKILL.md

**Files:**
- Create: `plugins/code-learner/skills/code-learner/SKILL.md`

- [ ] write frontmatter:
  - `name: code-learner`
  - `description:` with trigger phrases: "code learner", "learn code", "drill code", "explain this code", "study code from repo"
  - `argument-hint: <language (optional)>`
  - `allowed-tools: Bash, Read, Glob, Grep, AskUserQuestion`
- [ ] write **session start**: use `AskUserQuestion` for:
  1. Language — options: auto-detect (default, runs `pick-snippet.py detect --repo .`), Go, Python, other
  2. Focus for today — options: Language mechanics, Design patterns, Mixed (escalate as session goes)
- [ ] write **snippet loop** instructions:
  1. call `${CLAUDE_PLUGIN_ROOT}/scripts/pick-snippet.py pick --lang <lang> --repo .` via Bash, parse JSON
  2. display code block with `file:startLine-endLine` header
  3. ask open-ended: "Walk me through what this code does."
  4. internally use `constructs[].kind` + `constructs[].name` to build a checklist — check user answer against each item (keyword = explain what it does; function/class = explain purpose and behavior)
  5. for each missed construct: ask targeted follow-up citing `name` and `kind`
  6. always ask one Socratic follow-up even on full-credit answers ("why use `<name>` here instead of `<alternative>`?")
- [ ] write **struggle handling** instructions: if user says unfamiliar / doesn't know:
  1. ask "what specifically is unfamiliar?" (single follow-up)
  2. explain the construct with a minimal standalone inline code example
  3. run `Grep` for the construct name in the repo and show up to 3 other usages with file:line
  4. provide a known documentation URL (Go: `pkg.go.dev`, Python: `docs.python.org`) and a fallback search query formatted as `"<construct> site:<domain>"`
  5. call `update` with `--weak` flag
- [ ] write **after each snippet**: call `update` without `--weak` (unless struggled); ask "Next snippet, or done?"
- [ ] write **session end** (`done`): call `summary --lang <lang>`, display output
- [ ] verify SKILL.md YAML frontmatter is valid (no tabs, correct indentation)
- [ ] verify all Bash calls use `${CLAUDE_PLUGIN_ROOT}/scripts/pick-snippet.py` (not hardcoded path)
- [ ] run YAML lint check: `python3 -c "import yaml; yaml.safe_load(open('SKILL.md').read().split('---')[1])"` — must pass before task 5

---

### Task 5: Add `commands/code-learner.md` (skill invocation entry point)

**Files:**
- Create: `plugins/code-learner/commands/code-learner.md`

- [ ] create thin command file that invokes the skill (consistent with cc-thingz convention for `/`-prefix invocation)
- [ ] verify command file follows cc-thingz `commands/*.md` format
- [ ] run tests — must pass before task 6

---

### Task 6: Verify acceptance criteria

- [ ] `python3 -m py_compile plugins/code-learner/skills/code-learner/scripts/pick-snippet.py` exits 0
- [ ] `python3 -m json.tool plugins/code-learner/.claude-plugin/plugin.json` exits 0
- [ ] `python3 -c "import yaml; yaml.safe_load(open('plugins/code-learner/skills/code-learner/SKILL.md').read().split('---')[1])"` exits 0
- [ ] end-to-end acceptance: run `python3 pick-snippet.py --test pick --lang python --repo .` from the repo root (using the fixture files created in Task 2c) → returns valid JSON with `file`, `lines`, `code`, and non-empty `constructs` array
- [ ] verify `--test` mode never creates `~/.claude/code-learner/` directory or any file under it
- [ ] run all previous test commands in sequence — all must pass

---

### Task 7: [Final] Update documentation

**Files:**
- Create: `README.md`
- Create: `plugins/code-learner/README.md`

- [ ] create top-level `README.md` describing the repo and listing the plugin
- [ ] create `plugins/code-learner/README.md` with: install instructions, usage examples (`/code-learner go`), progress file location, how to reset progress
- [ ] move this plan to `docs/plans/completed/` (`mkdir -p docs/plans/completed/`)

---

## Post-Completion

**Manual install test:**
- copy `plugins/code-learner/` to `~/.claude/plugins/code-learner/`
- run `/code-learner go` in a Go repo and verify session flow end-to-end
- verify `~/.claude/code-learner/go.json` is created and updated correctly after session

**Known limitations (v1):**
- Construct detection: Python uses AST (accurate); Go uses regex (may miss generics, embedded structs)
- JS/TS and Rust not supported in v1
- Git strategy skips very large commits — user may see fewer snippets in repos with bulk commits
