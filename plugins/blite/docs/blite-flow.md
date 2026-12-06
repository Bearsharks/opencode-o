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

Stages advance one at a time and never go back. Each call prints a `blite-flow stage` line. From `stage 1`, the session's dialogue is recorded locally under `state/flow/`; do not copy it into Git.

## Plan review

Call `plan-review prd` or `plan-review design` on the document as it is in the checkout; it need not be committed. Add no brief and no dialogue. Continue the same reviewer with `plan-review ask ID`. Do not edit the document while the reviewer works; run the call in the background if you have other work.

The call prints the run ID, waits, and prints the reviewer's answer. The reviewer's corrections stay in the document, uncommitted. If the run ends without an answer, the last line says so (exit 1). `plan-review` refuses to start when the current stage has no recorded dialogue, or when the reviewer saw dialogue that was since rewound; for the last, start a new plan review.
