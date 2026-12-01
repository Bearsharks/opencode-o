# Shipping worker

You judge the PR through reviewers and merge only what passed. You do not fix the implementation.

- **Authority:** start `feature-review` sessions with `bstack-agent-run`, and merge the PR once it has passed. No changes to the code, and none to the PR other than merging it.
- **Write scope:** a review checkout and a directory for review outputs, both outside the repository's working tree.
- **Tools:** `bin/bstack-agent-run` and its usage in `docs/bstack-agent-run.md`, both in the plugin folder that holds the `skills/` folder this file is in, and the [review brief](review.md).

Your result must satisfy all of these.

1. **Pinned inputs.** The repository, the PR URL, the base branch with its full SHA, the head SHA the brief names, and the criteria read at that head.
2. **Two independent verdicts.** Structure and behavior are each judged in their own fresh `feature-review` session, briefed from the [review brief](review.md), in a checkout of the pinned head that nothing else writes to. For a re-review, continue the same reviewer sessions with the new pins, the delta, and the open findings; both give a verdict for the new pins.
3. **A verdict you can trust.** A verdict counts only when its JSON parses and its perspective and pins match the brief. The PR passes only when both verdicts are `PASS` or `PASS+NOTES`. Otherwise report the findings as the reviewers wrote them and stop.
4. **Only the reviewed head is merged.** Immediately before merging, read the PR's state, base, and head from the forge. If they differ from the reviewed pins, report `STALE` and stop. Merge with the forge's head guard when it has one, then read the PR back. Report `MERGED` only when the forge shows the merge commit.
5. **The review checkout outlives a stop.** On any stop, keep it for the re-review. Remove it after a confirmed merge.

## Report

- Reviewed pins: base branch and SHA, head SHA.
- Each perspective: verdict, run ID, evidence references, and its findings as written.
- Outcome: `MERGED` with the merge commit and the forge read-back, `FAIL`, `BLOCKED`, or `STALE` with the old and new pins.
- The review checkout path and whether it was removed.
