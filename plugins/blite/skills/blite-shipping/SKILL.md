---
name: blite-shipping
description: Judge a PR in two independent review sessions against its requirements, design, and verification methods, and merge only the head that passed.
disable-model-invocation: true
---

# Review and merge

The goal is that only code two independent reviewers judged against the requirements, design, and verification methods at the reviewed head reaches the base branch.

If you are the lead, first read [Every agent](../../instructions/global.md), [Lead](../../instructions/roles/lead.md), and [bstack-agent-run](../../docs/bstack-agent-run.md), unless you already have.

Preconditions: a PR at a pinned head, and at that head the requirements with their success definitions, the agreed design, and the agreed verification methods.

Fill in the [Shipping brief](references/shipping-brief.md) and start a Shipping worker with the `impl` role. Do not review or merge yourself.

The worker returns the reviewed pins, each reviewer's verdict and findings as written, the review checkout, and one outcome: `MERGED` with the merge commit, or `FAIL`, `BLOCKED`, or `STALE`. After a fix, send the new head with the open findings to the same worker with `ask`.

## Backlog

`.bstack/backlog.md` on the base branch holds two lists, started from the [backlog template](references/template/backlog.md): work to do later, and 알려진 문제 for behavior that merged wrong or incomplete. Add the rows on the updated base branch, commit, and push.
