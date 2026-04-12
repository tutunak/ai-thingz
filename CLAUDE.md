# CLAUDE.md — ai-thingz repo knowledge

## Project structure

```
plugins/<name>/
  .claude-plugin/plugin.json   # plugin metadata
  skills/<name>/SKILL.md       # skill definition (YAML frontmatter + markdown body)
  commands/<name>.md           # slash-command entry point
  scripts/                     # top-level helper scripts (if any)
  tests/                       # pytest test suite
    fixtures/                  # sample.py, sample.go, go-repo/, progress/go.json
```

## Plugin discovery

No `skills` field in `plugin.json` — skills are auto-discovered from `skills/*/SKILL.md`.

## Test commands

```bash
# Syntax check the helper script
python3 -m py_compile plugins/code-learner/skills/code-learner/scripts/pick-snippet.py

# Validate plugin.json
python3 -m json.tool plugins/code-learner/.claude-plugin/plugin.json

# Validate SKILL.md YAML frontmatter
python3 -c "import yaml; yaml.safe_load(open('plugins/code-learner/skills/code-learner/SKILL.md').read().split('---')[1])"

# Run full test suite
python3 -m pytest plugins/code-learner/tests/ -v

# Dry-run smoke test
python3 plugins/code-learner/skills/code-learner/scripts/pick-snippet.py --test pick --lang python --repo plugins/code-learner/tests/fixtures
```

## Dry-run convention

`--test` flag gates all filesystem writes via a module-level `dry_run: bool` that is set once in
`main()` and threaded into every function that touches the filesystem. No writes happen in test
mode; `save_progress` prints `[dry-run] would write ...` to stdout instead.

## Fixture layout

```
plugins/code-learner/tests/fixtures/
  sample.py          # Python file: greet(), fetch_data(), DataProcessor class
  sample.go          # Go file: Server struct, methods, defer, goroutine, chan, select
  go-repo/           # Minimal Go repo: main.go, handler.go, util.go (for detect tests)
  progress/go.json   # Progress fixture (snippet_count=5, weak_spots=[chan])
```

## Language support (v1)

| Language | Detection   | Notes                                              |
|----------|-------------|----------------------------------------------------|
| Python   | `ast` module | Accurate; collects FunctionDef, AsyncFunctionDef, ClassDef |
| Go       | regex        | Known gaps: generics, embedded structs not handled |

JS/TS and Rust are not supported in v1.

## Key construct names (Go)

- `goroutine` — detected via `\bgo\s+func\b` (not bare `\bgo\b`, to avoid import-path false positives)
- `chan` — detected via `\bchan\b`
- `defer`, `select` — detected via word-boundary patterns
- `interface` is captured by the type-declaration detector (`_RE_GO_TYPE`), not as a keyword

## snippet_count semantics

`snippet_count` increments by 1 on every `update` call (regardless of date). It tracks total
snippets shown across all sessions for the language.
