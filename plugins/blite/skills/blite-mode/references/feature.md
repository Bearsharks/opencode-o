# Feature playbook

<!-- blite-flow policy
{"work_root":".bstack","archive":"archive","lead_stages":4,"plan":{"file":"index.md","skill":"blite-plan"}}
-->

This playbook is for requests to build a feature.

The goal is the feature the user asked for, proven with the least implementation and verification time. The user sets the requirements; everything after that is yours.

## Requirements and size

Before the first discussion, run `blite-flow stage 1 --work .bstack/<name>`. With the user, agree the requirements and the policies the work changes or removes, as [blite-plan](../../blite-plan/SKILL.md) defines them, and the size of the work. This is the only agreement you ask for. Success definitions and policy changes are the user's; change or add one only with the user.

| Size | When | Then |
|---|---|---|
| Simple | The change stays local, such as a value, an asset, geometry, text, or a contained bug fix. It adds no state and changes no saved data or contract between modules, and one run or a look shows the result. Finding where to change may still take investigation | Run `blite-flow stage end`. Make the change, run that check, commit, and push to the base branch. Nothing below applies. |
| Procedure | The change adds or moves state, changes saved data or a contract between modules, or holds several requirements whose verification needs designing | The four steps below. |
| Split | The request holds results that can ship and be verified separately, and one plan for all of them would be large | Run `blite-flow stage end`. Add each piece to `백로그` in order, then take the first and size it again. |

## Steps

A step is finished when its artifact exists as its skill defines it.

| Step | Who | Artifact, in the bstack folder unless stated | Defined by |
|---|---|---|---|
| 1. Plan | Lead, then the plan reviewer | `index.md` | [blite-plan](../../blite-plan/SKILL.md) |
| 2. Implement | `impl` worker | Verified implementation, with `evidence/implementation.md` | [blite-build](../../blite-build/SKILL.md) |
| 3. Clean up and open the PR | `impl` worker | A ready PR at a pinned head, with the bstack folder archived | [blite-build](../../blite-build/SKILL.md) |
| 4. Review and merge | Shipping worker with two `feature-review` sessions | Both verdicts and the merge commit | [blite-shipping](../../blite-shipping/SKILL.md) |

On entering each later step, run `blite-flow stage <step number>` once. Do not go back a number when you revise the plan. When the work ends, run `blite-flow stage end`.

Step 1 ends with one `blite-flow plan-review`. Its answer does not gate step 2.

Nothing after the requirements waits for the user: committing and pushing the feature branch, opening the PR, merging a PR that passed step 4, and adding to the backlog are part of the work.

## Rework

If a fix brings the implementation into line with the plan, send it back to implementation; the sources to name are `index.md` and `evidence/implementation.md`. If the plan must change, interrupt any implementation worker still running, revise `index.md`, and delegate again. Keep the current stage while revising.

## When review does not pass

Find why the Shipping findings were missed and fix the change, not only the findings. Follow the rework path above, then send the new PR head back to the same Shipping run. When a finding carries `check`, change the verification method along the rework path: drop what the success definition does not need, or add the observed counterexample.

Escalate to the user if a finding says it cannot be closed, or if the PR has been reworked twice and still does not pass.

## Backlog

After `MERGED`, work that was found but is not among the plan's verification methods goes to `백로그`, and behavior that merged wrong or incomplete goes to `알려진 문제`.

## Finish

Reply with what was built, each requirement with the evidence that passed it, the merge commit, the verification methods changed on a reviewer's direction, and open decisions.
