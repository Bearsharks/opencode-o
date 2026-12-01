# Feature playbook

<!-- blite-flow policy
{"work_root":".bstack","archive":"archive","lead_stages":5,"implement_from_stage":3,"plan_reviews":{"prd":{"file":"index.md","skill":"blite-feature","approved_from_stage":2},"design":{"file":"design.md","skill":"blite-design","requires":"prd","approved_from_stage":3}}}
-->

This playbook is for requests to build a feature.

The goal is a feature that works for the user, proven by verification methods agreed before implementation and judged by reviewers who did not write the feature.

Five steps take one feature from request to merge. A step is finished when its artifact exists as its skill defines it. Do not start a step before the preceding artifact is final.

| Step | Who | Artifact, in the bstack folder unless stated | Defined by |
|---|---|---|---|
| 1. PRD | Lead with the user, then the PRD reviewer | Reviewed `index.md` | [blite-feature](../../blite-feature/SKILL.md) |
| 2. Design and verification | Lead with the user, then the design reviewer | Reviewed `design.md` | [blite-design](../../blite-design/SKILL.md) |
| 3. Implement | `impl` worker | Verified implementation, with `evidence/implementation.md` | [blite-build](../../blite-build/SKILL.md) |
| 4. Clean up and open the PR | `impl` worker | A ready PR at a pinned head, with the bstack folder archived | [blite-build](../../blite-build/SKILL.md) |
| 5. Review and merge | Shipping worker with two `feature-review` sessions | Both verdicts and the merge commit | [blite-shipping](../../blite-shipping/SKILL.md) |

## Stages

Before the first discussion of step 1, run `blite-flow stage 1 --work .bstack/<name>`. On entering each later step, run `blite-flow stage <step number>` once, before its first guidance or proposal. Do not go back a number when you revise an earlier artifact. When the work ends, run `blite-flow stage end`.

## Reviewed handoffs

Steps 1 and 2 end with a plan review. Commit the user-approved draft, then run `blite-flow plan-review prd` for `index.md` or `blite-flow plan-review design` for `design.md`; continue the same reviewer with `blite-flow plan-review ask <ID>`. The document is final at the commit that `blite-flow: approved <commit>:<path>` names, which includes the reviewer's corrections when it made any. No second sign-off is needed when the reviewer made the correction.

Step 2 works from `index.md` at the approved commit that `blite-flow stage 2` prints, read with `git show`. If `stage` refuses, settle the plan review it names first.

Delegate implementation and rework from step 3 on, with `bstack-agent-run run --role impl …` or `bstack-agent-run ask …` from the feature checkout. If the launcher refuses, settle what it names, then delegate. Show the user an artifact at the commit its review named, not a reconstruction from chat or from a draft.

## After step 2

Committing and pushing the feature branch, opening the PR, merging a PR that passed step 5, and adding to the backlog after the merge are part of the work.

## Rework

If a fix brings the implementation into line with the approved requirements, design, and verification methods, send it back to implementation without asking for approval again; the sources to name are `design.md` and `evidence/implementation.md`. If any of those agreements need to change, interrupt any implementation worker still running, then revise them in dependency order: requirements, then the design with its verification methods. Get the user's approval for each change. Settle the review of each revised document before delegating again; after a change to the requirements, that includes `design.md` even when it is unchanged. Keep the current stage while revising earlier artifacts.

## When review does not pass

Find why the Shipping findings were missed and fix the change, not only the findings. Follow the rework path above, then send the new PR head back to the same Shipping run. When a finding carries `check`, change the verification method with the user along the rework path: drop what the success definition does not need, or add the observed counterexample.

Escalate to the user if a finding says it cannot be closed, or if the PR has been reworked twice and still does not pass.

## Backlog

After `MERGED`, work that was found but is not among the agreed verification methods goes to `백로그`, and behavior that merged wrong or incomplete goes to `알려진 문제`.

## Finish

Reply with what was built, each requirement with the evidence that passed it, the merge commit, the verification methods changed on a reviewer's direction, and open decisions.
