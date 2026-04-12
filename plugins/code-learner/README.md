# code-learner

An interactive Claude Code skill that teaches programming by drilling code from your own repo.
It picks snippets from recent commits or the codebase, asks you to explain the code, and uses
Socratic follow-ups to deepen understanding. Progress is saved between sessions.

## Installation

Copy or symlink the plugin directory into `~/.claude/plugins/`:

```bash
# Copy
cp -r plugins/code-learner ~/.claude/plugins/code-learner

# Or symlink (changes in this repo are reflected immediately)
ln -s "$(pwd)/plugins/code-learner" ~/.claude/plugins/code-learner
```

## Usage

Start a session with an explicit language:

```
/code-learner go
/code-learner python
```

Or let the skill auto-detect the dominant language in the current repo:

```
/code-learner
```

During a session the skill will:

1. Pick a snippet from your repo (recent commits first, then fallback to full codebase)
2. Ask you to walk through what the code does
3. Follow up on any constructs you missed
4. Ask at least one Socratic question even on correct answers
5. Offer detailed explanations with inline examples and repo cross-references if you are stuck

After each snippet you can continue (`next snippet`) or end the session (`done`).
Ending a session prints a summary of constructs covered and weak spots identified.

## Progress File

Progress is stored in `~/.claude/code-learner/<lang>.json`, for example:

```
~/.claude/code-learner/go.json
~/.claude/code-learner/python.json
```

Example contents:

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

## Resetting Progress

Delete the progress file for the language you want to reset:

```bash
rm ~/.claude/code-learner/go.json
```

The next session will start fresh with an empty construct history.

## Dry-run / test mode

Pass `--test` to any subcommand to skip all filesystem writes. This is safe for CI and for
exploring the script's behaviour without affecting real progress files:

```bash
python3 pick-snippet.py --test pick --lang python --repo .
python3 pick-snippet.py --test update --lang go --constructs "defer,goroutine"
python3 pick-snippet.py --test summary --lang go
```

## --repo flag

All subcommands that touch files accept `--repo <path>` (default: current directory). The
SKILL.md passes `--repo .` by default so the skill always operates on the user's current repo.

## Language auto-detection

`detect` returns an unambiguous language only when the file-count difference between Go and
Python is **≥ 2** AND only one language is present (or there is a clear majority). If both
languages have files and the difference is fewer than 2, the output is:

```json
{"error": "ambiguous: go=3 python=4"}
```

In that case the skill prompts the user to choose manually.

## Supported Languages

| Language | Detection method | Notes                                         |
|----------|-----------------|-----------------------------------------------|
| Go       | regex           | Known gap: generics and embedded structs not detected |
| Python   | AST (`ast` module) | Accurate for FunctionDef, AsyncFunctionDef, ClassDef |

JS/TS and Rust are not supported in v1.

## snippet_count

`snippet_count` increments by 1 on every `update` call. It tracks how many snippets you have
been shown in total for that language across all sessions.
