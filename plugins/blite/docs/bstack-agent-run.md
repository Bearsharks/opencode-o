# bstack-agent-run

`bin/bstack-agent-run` starts a worker in its own session, keeps the worker's transcript out of the caller's context, and returns only the worker's final answer. It records every run under `state/runs/` in the plugin folder. It does not judge the work.

In a Claude Code session it is `${CLAUDE_PLUGIN_ROOT}/bin/bstack-agent-run`; from a checkout, use the absolute path to `plugins/blite/bin/bstack-agent-run`. Run it from the target repository.

```text
bstack-agent-run run --role <impl|hard|explore|feature-review> (--brief FILE | --message TEXT) [--title TITLE] [--worktree[=NAME]] [--bg] [--model MODEL] [--fast]
bstack-agent-run ask ID (--brief FILE | --message TEXT) [--bg] [--fast] [--compact]
bstack-agent-run steer ID (--brief FILE | --message TEXT)
bstack-agent-run queue ID (--brief FILE | --message TEXT)
bstack-agent-run interrupt ID
bstack-agent-run wait ID [--timeout SEC]
bstack-agent-run result ID
bstack-agent-run status [ID]
bstack-agent-run brief-bundle ID
bstack-agent-run config
```

`--brief -` reads the brief from stdin. Plan reviews are started with [blite-flow](blite-flow.md), not here.

## Roles

A role selects a model and an instruction file from `config/models.json`; `config` prints them. `hard` has the instructions of `impl` and a stronger model. `feature-review` is every independent review that takes a brief. `--model` overrides the role's model, and `--fast` (or `BSTACK_FAST=1` for the session) selects its configured fast model.

## What the script does not tell you

- **Every worker already has its instructions.** The script puts the common instruction file and the role's file in front of the brief, unless the brief's first line is `NO-PREAMBLE`.
- **`--bg` returns a run ID, not a result.** `wait ID` blocks until the run ends.
- **Process status is not the work's status.** `done` with exit code 0 means the worker finished. Whether the work passed is in the worker's answer.
- **A foreground `run` or `ask` prints at most 6,000 characters of the answer.** `wait` and `result` print all of it.
- **`ask` continues the session of an earlier run.** `run` starts a new one. `ask --compact` (OpenCode, Codex, and Claude Code workers) summarizes the session and waits for the summary before sending the message.
- **`steer` and `queue` reach a worker that is still running.** `steer` arrives at its next step, `queue` after its current turn. A plan reviewer refuses both, and refuses `ask` from here; continue it with `blite-flow plan-review ask ID`.
- **`interrupt` then `brief-bundle` hands a task over.** `brief-bundle` prints the original brief, every later message, and the last result, which is what a fresh worker needs.

## Feature implementation

While your session has a feature at stage 3 or later, `run --role impl|hard` and `ask` of such a run attach the approved PRD and design pins to the brief. They refuse to start before stage 3, from another checkout, with `--worktree`, or when a plan review is missing, unresolved, or does not match the current file. Settle what the refusal names, then launch again. Outside a feature, they start as usual.
