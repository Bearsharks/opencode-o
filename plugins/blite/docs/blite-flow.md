# blite-flow

`bin/blite-flow` keeps a feature's stages and plan reviews. In a Claude Code session it is `${CLAUDE_PLUGIN_ROOT}/bin/blite-flow`; run it from the feature checkout, as a direct foreground Bash call, not inside a compound command, in a session with the plugin enabled.

```text
blite-flow stage 1 --work .bstack/<name>
blite-flow stage <number>
blite-flow stage end
blite-flow plan-review prd|checks [--bg]
blite-flow plan-review ask ID [--bg]
```

## Stages

Stages advance one at a time and never go back. Each call prints a `blite-flow stage` line. From `stage 1`, the session's dialogue is recorded locally under `state/flow/`; do not copy it into Git.

## Plan review

Commit the draft, then call `plan-review prd` or `plan-review checks`. Add no brief and no dialogue. Continue the same reviewer with `plan-review ask ID`. Do not write to the checkout while the reviewer works.

The answer is `STATUS: done` with `EVIDENCE: nothing missed | <SHA>`, where that commit's file is the approved version, or `STATUS: blocked` with the findings. `plan-review` refuses to start when the draft is not committed as it is in the checkout, when the current stage has no recorded dialogue, when `checks` has no approved current PRD, or when the reviewer saw dialogue that was since rewound; for the last, start a new plan review.
