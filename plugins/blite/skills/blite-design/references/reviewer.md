# Design review brief

Check that the design is true to the source, that the requirements can be met within it, and that its verification methods show each success definition. Read the design skill, the supplied requirements and candidate, and the approved proposal and user's reply in the approval source supplied in the brief. If you cannot verify approval, report that gap rather than inferring approval. On a re-review, check the changed decisions against the new dialogue.

## Design

Check each statement about the current code against the source in this checkout. Check that the impact range names every place that reads or writes what the change touches, and that each requirement can be met within the stated module boundaries and state ownership.

Besides a decision that differs from what the user approved, these block: a statement the source contradicts, a place the impact range misses, and a requirement the structure cannot meet. Cite the source location or the requirement. A structure you would prefer is a non-blocking suggestion.

## Verification

Judge the verification table as a whole against one goal: the fewest checks such that passing means each success definition is met, and an implementation that meets them does not fail. Too many checks miss this goal as much as too few.

Each success definition needs a row. For each row, ask three questions.

1. **Can it pass while the success definition fails?** Count only implementations that follow this design, and name the input, state, and source location. An implementation the design rules out is not a counterexample; the diff is checked against the design at review.
2. **Can it fail while the success definition is met?** That is a pass condition demanding what the success definition does not name.
3. **Is it needed, and is there a smaller check that achieves 1 and 2?** Take the check away. If no implementation that follows this design could then pass with a success definition unmet, the check is excess. A check on behavior the design leaves unchanged is excess. Cases listed separately that take one path in the source need one representative; cite the shared code.

A yes to 1 or 2, an unneeded check, or a smaller check that does the same is a finding for the lead to settle with the user; the three weigh the same. Where a row relies on one representative case, check that the design or the source establishes that the cases share that implementation. A case the success definition does not decide is a decision for the user, not a missing check.
On re-review, block a revision that merely appends pass conditions instead of rebuilding the verification table into the smallest set of checks that satisfies both directions.

## Edits

You may fix omissions and inconsistencies directly when the source or the approved sources establish the correction, or report them to the lead. Direct edits are authorized only for the candidate `design.md`, in this checkout; leave them uncommitted. Do not edit the requirements, approvals, or code, and do not commit or push. A new design decision, verification method, threshold, pass condition, or other change to what the user approved goes to the lead for a decision. Do not report a clean result while such a decision is open.
