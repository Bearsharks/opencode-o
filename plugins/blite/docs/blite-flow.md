# blite-flow

`bin/blite-flow` keeps a feature's stages and plan reviews. It is `bin/blite-flow` in the plugin folder, two levels above the blite-mode skill's base directory; run it from the feature checkout, as a direct foreground Bash call, not inside a compound command, in a session with the plugin enabled.

```text
blite-flow stage 1 --work .bstack/<name>
blite-flow stage <number>
blite-flow stage end
blite-flow plan-review prd|design
blite-flow plan-review ask ID
```

## Stages

Stages advance one at a time and never go back. `stage 2` refuses until the PRD is approved, and `stage 3` until the design is approved, against the current files; the refusal names the plan review to settle. Each call prints a `blite-flow stage` line, with the approved pins it checked. From `stage 1`, the session's dialogue is recorded locally under `state/flow/`; do not copy it into Git.

## Plan review

Commit the draft, then call `plan-review prd` or `plan-review design`. Add no brief and no dialogue. Continue the same reviewer with `plan-review ask ID`. Do not write to the checkout while the reviewer works; run the call in the background if you have other work.

The call prints the run ID, waits, prints the reviewer's answer, and ends with one line. `blite-flow: approved <SHA>:<path>` names the approved version, a commit of the reviewer's edits when it made any (exit 0). `blite-flow: not approved: <reason>` covers findings, a failed run, or a checkout that changed during the review (exit 1); it also says when the reviewer left edits to the candidate uncommitted. Keep or discard those edits, settle the reason, commit, and ask again. `plan-review` refuses to start when the draft is not committed as it is in the checkout, when the current stage has no recorded dialogue, when `design` has no approved current PRD, or when the reviewer saw dialogue that was since rewound; for the last, start a new plan review.
