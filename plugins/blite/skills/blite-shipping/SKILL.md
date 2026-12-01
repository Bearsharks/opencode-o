---
name: blite-shipping
description: Judge a PR in two independent review sessions against its requirements, design, and verification methods, and merge only the head that passed.
disable-model-invocation: true
---

# Review and merge

The goal is that only code two independent reviewers judged against the requirements, design, and verification methods at the reviewed head reaches the base branch.

Preconditions: a PR at a pinned head, and at that head the requirements with their success definitions, the agreed design, and the agreed verification methods.

Fill in the [Shipping brief](references/shipping-brief.md) and start a Shipping worker with the `impl` role. The worker's instructions are in the files the brief points to; you do not need to read them. Do not review or merge yourself.

The worker returns the reviewed pins, each reviewer's verdict and findings as written, the review checkout, and one outcome: `MERGED` with the merge commit, or `FAIL`, `BLOCKED`, or `STALE`. After a fix, send the new head with the open findings to the same worker with `ask`.
