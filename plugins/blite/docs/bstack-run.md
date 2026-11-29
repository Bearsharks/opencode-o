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

Use `bstack-run stage 1 --work .bstack/<name>`, `bstack-run stage <number>`, and `bstack-run stage end` as direct foreground Bash calls from the repository, not inside a compound command. Start or resume Claude Code with the plugin enabled so its `SessionStart` hook can identify the current session. Turn-end and pre-compaction hooks sync the active conversation into `state/lead/<session-id>.jsonl` inside the plugin. Each dialogue record has a message ID, turn ID, stage, and speaker. The log is local and Git-ignored; do not commit it or copy it into Git. It records text and question/answer exchanges, not hidden reasoning, ordinary tool output, or attachment contents.

## Verify a single-file review

```text
bstack-run run --role review --document prd [--previous SHA:PATH] [--bg]
bstack-run run --role review --document checks [--previous SHA:PATH] [--bg]
bstack-run ask ID [--previous SHA:PATH] [--bg]
```

Run from the feature checkout. The runner finds the document in the active feature folder, pins it to `HEAD`, and requires the worktree and index versions to match. `checks` also requires and attaches the current approved PRD Git pin from the review records. Use `--previous` when amending an earlier approved version; a follow-up inherits that pin. Do not write to the checkout while the reviewer works.

Document review syncs the lead log immediately before launch and automatically attaches the current stage's original text. It stops if that stage has no dialogue. `ask ID` reuses the same document and reviewer, pins the new `HEAD`, and sends only messages that reviewer has not confirmed receiving. A completed reply confirms delivery even if its verdict is blocked; a failed, interrupted, or unanswered turn does not. A new reviewer gets the whole current-stage slice. This mode uses the configured reviewer, without model, launcher, fast-mode, or compaction overrides. Keep the private run briefs out of Git.

Manual review still uses `--brief` or `--message` on both `run` and `ask` and does not read the lead log. When using a manual single-file review, include one `Candidate: <full draft commit SHA>:<repository-relative file path>` line and an authorized approval source.

For a guarded worker launch, `run` and `ask` find the latest review turns in the run history and attach the verified Git pins (`SHA:path`) to the worker brief. The current working file, staged file, and HEAD must all match each pin. For a Checks review produced by document mode, its approved PRD content must match the current approved PRD. If a reviewer made a correction, only the candidate file may differ in that commit. Missing reviews, newer unresolved turns, and mismatched files stop the launch before a worker or a launch record is created. Unrelated commits and an unchanged Git rename do not invalidate the review.

The launch policy is declared by the workflow, not by caller flags. The runner identifies the work folder from its documents in the checkout, including newly archived work on a feature branch, and keeps the work folder bound for `ask`. When several eligible folders are present, run from inside the intended work folder. For guarded launches, create or select the Git checkout before calling the runner instead of passing `--worktree`.
