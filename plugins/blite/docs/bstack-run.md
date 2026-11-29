# bstack-run

`bin/bstack-run` starts a worker in its own session, keeps the worker's transcript out of the caller's context, and returns only the worker's final answer. It records every run under `state/runs/` in the plugin folder. It does not judge the work.

In a Claude Code session it is `${CLAUDE_PLUGIN_ROOT}/bin/bstack-run`; from a checkout, use the absolute path to `plugins/blite/bin/bstack-run`. Run it from the target repository.

```text
bstack-run run --role <impl|hard|explore|review> (--brief FILE | --message TEXT) [--title TITLE] [--worktree[=NAME]] [--bg] [--model MODEL] [--fast]
bstack-run ask ID (--brief FILE | --message TEXT) [--bg] [--fast] [--compact]
bstack-run stage NUMBER|end [--work PATH]
bstack-run steer ID (--brief FILE | --message TEXT)
bstack-run queue ID (--brief FILE | --message TEXT)
bstack-run interrupt ID
bstack-run wait ID [--timeout SEC]
bstack-run result ID
bstack-run status [ID]
bstack-run brief-bundle ID
bstack-run config
```

`--brief -` reads the brief from stdin.

## Roles

A role selects a model and an instruction file from `config/models.json`; `config` prints them. `hard` has the instructions of `impl` and a stronger model. `--model` overrides the role's model, and `--fast` (or `BSTACK_FAST=1` for the session) selects its configured fast model.

## What the script does not tell you

- **Every worker already has its instructions.** The script puts the common instruction file and the role's file in front of the brief, unless the brief's first line is `NO-PREAMBLE`.
- **`--bg` returns a run ID, not a result.** `wait ID` blocks until the run ends.
- **Process status is not the work's status.** `done` with exit code 0 means the worker finished. Whether the work passed is in the worker's answer.
- **A foreground `run` or `ask` prints at most 6,000 characters of the answer.** `wait` and `result` print all of it.
- **`ask` continues the session of an earlier run.** `run` starts a new one. `ask --compact` (OpenCode and Codex workers) summarizes the session and waits for the summary before sending the message.
- **`steer` and `queue` reach a worker that is still running.** `steer` arrives at its next step, `queue` after its current turn.
- **`interrupt` then `brief-bundle` hands a task over.** `brief-bundle` prints the original brief, every later message, and the last result, which is what a fresh worker needs.

## Record lead dialogue

Call `bstack-run stage 1 --work .bstack/<name>`, `bstack-run stage <number>`, and `bstack-run stage end` as direct foreground Bash calls from the repository, not inside a compound command, in a Claude Code session with the plugin enabled. Each prints a `bstack-stage` line, and a stage out of order is refused. Document review takes its dialogue from the stage these calls set. The dialogue log under `state/lead/` is local; do not commit it or copy it into Git.

## Verify a single-file review

```text
bstack-run run --role review --document prd [--previous SHA:PATH] [--bg]
bstack-run run --role review --document checks [--previous SHA:PATH] [--bg]
bstack-run ask ID [--previous SHA:PATH] [--bg]
```

Commit the draft, then run from the feature checkout. Add `--previous` with the approved version's pin when amending an approved document; `ask` keeps it. Add no brief or dialogue: the runner attaches the instructions, the draft, and the dialogue of the current stage. Do not write to the checkout while the reviewer works.

The answer is `STATUS: done` with `EVIDENCE: nothing missed | <SHA>`, where that commit's file is the approved version, or `STATUS: blocked` with the findings. The runner refuses to start when the draft is not committed as it is in the checkout, when the current stage has no recorded dialogue, or, for `checks`, when the current PRD is not approved.

For a manual single-file review, pass `--brief` or `--message` and include one `Candidate: <full draft commit SHA>:<repository-relative file path>` line and the approval source yourself.

## Guarded worker launch

`run --role impl|hard` and `ask` of such a run attach the approved PRD and Checks pins to the brief. They refuse to start when either review is missing or unresolved, when the current file differs from the approved one, or when the Checks review was not against the current approved PRD. Settle that review, then launch again.

When several work folders are present, run from inside the intended one. Create or select the Git checkout before calling the runner instead of passing `--worktree`.
