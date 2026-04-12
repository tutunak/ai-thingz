# ai-thingz

A collection of Claude Code plugins and skills for AI-assisted development workflows.

## Plugins

### code-learner

An interactive Claude Code skill that teaches programming by drilling code from your own repo.
The skill picks snippets from recent commits or the codebase, asks you to explain behavior,
evaluates answers against a construct checklist, and uses Socratic follow-ups to deepen understanding.
Progress is persisted across sessions.

See [plugins/code-learner/README.md](plugins/code-learner/README.md) for installation and usage.

## Repository Structure

```
plugins/          Plugin directories (one sub-directory per plugin)
docs/plans/       Implementation plans
```
