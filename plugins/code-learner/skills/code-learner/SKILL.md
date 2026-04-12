---
name: code-learner
description: >
  Interactive coding drill that teaches programming by walking through real snippets from the user's own repo.
  Activates on "code learner", "learn code", "drill code", "explain this code", "study code from repo",
  or when user wants to practice understanding code constructs in their project.
argument-hint: <language (optional)>
allowed-tools:
  - Bash
  - Read
  - Glob
  - Grep
  - AskUserQuestion
---

# Code Learner

Teach programming by drilling real code from the user's own repo with Socratic follow-ups.

## Session Start

### Step 1: Determine Language

If the user passed an argument (e.g. `/code-learner go`), use that as `<lang>` and skip straight to Step 2.

Otherwise, first try auto-detection:

```bash
${CLAUDE_PLUGIN_ROOT}/skills/code-learner/scripts/pick-snippet.py detect --repo .
```

Parse the JSON result:
- If `{"language": "<lang>"}` — use that language; confirm to the user: "Detected language: **<lang>**."
- If `{"error": "..."}` — use AskUserQuestion to ask the user:

```json
{
  "questions": [{
    "question": "Which language would you like to drill today?",
    "header": "Language selection",
    "options": [
      {"label": "Go", "description": "Drill Go code from this repo"},
      {"label": "Python", "description": "Drill Python code from this repo"},
      {"label": "Other", "description": "Enter language name manually"}
    ],
    "multiSelect": false
  }]
}
```

If "Other" is selected, ask as a free-text follow-up: "Which language?" and use that value as `<lang>`.

### Step 2: Choose Focus

Use AskUserQuestion:

```json
{
  "questions": [{
    "question": "What would you like to focus on today?",
    "header": "Session focus",
    "options": [
      {"label": "Language mechanics", "description": "Core syntax, keywords, idioms (defer, goroutines, comprehensions, etc.)"},
      {"label": "Design patterns", "description": "Structure, abstractions, interfaces, patterns used in this repo"},
      {"label": "Mixed", "description": "Alternate between mechanics and patterns as session progresses"}
    ],
    "multiSelect": false
  }]
}
```

Store the selected focus in session context as `<focus>` for reference in follow-ups. Let the user know we're starting and dive into the first snippet.

---

## Snippet Loop

Repeat the following steps for each snippet until the user says "done".

### Step 1: Pick a Snippet

Run:

```bash
${CLAUDE_PLUGIN_ROOT}/skills/code-learner/scripts/pick-snippet.py pick --lang <lang> --repo .
```

Parse the returned JSON:
```json
{
  "file": "<relative/path/to/file>",
  "lines": "<start>-<end>",
  "code": "<source code string>",
  "constructs": [
    {"name": "<name>", "kind": "<function|method|class|keyword|type>", "signature": "<sig>"}
  ]
}
```

### Step 2: Display the Snippet

Show the code block with a header indicating file and line range:

```
**<file>:<lines>**
```<lang>
<code>
```
```

### Step 3: Ask the User to Explain

Ask open-ended:

> "Walk me through what this code does."

### Step 4: Evaluate Against Construct Checklist

Using the `constructs` array from the JSON, build an internal checklist:

- For each entry with `kind = "function"` or `kind = "method"` or `kind = "class"`: check whether the user explained the **purpose and behavior** of that construct.
- For each entry with `kind = "keyword"` or `kind = "type"`: check whether the user explained **what it does** in context.

Do NOT string-match mechanically — use judgment to determine whether the explanation covers the construct's semantics.

### Step 5: Targeted Follow-Ups for Missed Constructs

For each construct the user missed or explained incorrectly, ask a targeted question that names the construct:

- keyword example: "You mentioned the function body — what does `<name>` do in this context?"
- function/method example: "What is `<name>` responsible for? When would you call it?"
- type/class example: "What does the `<name>` type represent here?"

Ask one follow-up per missed construct. Wait for the user's response before moving to the next.

### Step 6: Struggle Handling

If the user indicates they are unfamiliar, unsure, or says they don't know for any construct — follow this procedure:

1. Ask: "What specifically is unfamiliar about `<name>`?" (single follow-up)
2. Explain the construct with a **minimal standalone inline code example** that illustrates the concept clearly.
3. Search for other usages in the repo:
   ```bash
   # Run Grep for the construct signature across relevant source files
   ```
   Use the Grep tool to search in `*.go` or `*.py` files (depending on `<lang>`). Show up to 3 results with `file:line` references.

   **Important**: Always grep using `constructs[].signature`, NOT `constructs[].name`. For keyword constructs the name is a label (e.g. `goroutine`) while the signature is the actual source pattern (e.g. `go func`). Grepping for `goroutine` would match only comments; grepping for `go func` finds real usages.
4. Provide a documentation URL and fallback search query:
   - Go: `https://pkg.go.dev` — search query: `"<name> site:pkg.go.dev"`
   - Python: `https://docs.python.org` — search query: `"<name> site:docs.python.org"`
5. Call update with `--weak` flag (see After Each Snippet below) — this marks the construct as a weak spot for future reinforcement.

### Step 7: Socratic Follow-Up

After covering all constructs (whether the user nailed it or needed help), always ask **one Socratic follow-up** to deepen understanding. Examples:

- "Why use `<name>` here instead of `<alternative>`?"
- "What would happen if you removed `<name>` from this code?"
- "How would you test the behavior of `<name>` in isolation?"
- "Is there a scenario where this approach could cause a problem?"

Tailor the question to the specific construct and the `<focus>` the user selected at session start.

---

## After Each Snippet

### Record Progress

If the user struggled (went through struggle handling for any construct):
```bash
${CLAUDE_PLUGIN_ROOT}/skills/code-learner/scripts/pick-snippet.py update --lang <lang> --constructs "<comma,separated,names>" --weak
```

Otherwise (no struggle):
```bash
${CLAUDE_PLUGIN_ROOT}/skills/code-learner/scripts/pick-snippet.py update --lang <lang> --constructs "<comma,separated,names>"
```

`<comma,separated,names>` is the `name` field of every construct in the snippet's `constructs` array joined by commas.

### Ask to Continue

> "Ready for the next snippet, or would you like to stop here?"

- If the user says **next** (or similar) — return to the top of the Snippet Loop.
- If the user says **done** (or similar) — proceed to Session End.

---

## Session End

When the user is done, run:

```bash
${CLAUDE_PLUGIN_ROOT}/skills/code-learner/scripts/pick-snippet.py summary --lang <lang>
```

Display the output verbatim. Then close the session with a brief encouraging note about the constructs covered and any weak spots to revisit.
