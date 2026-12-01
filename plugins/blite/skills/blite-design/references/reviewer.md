# Design review brief

Check that the design is true to the source, that the requirements can be met within it, and that its verification methods show each success definition. Read the design skill, the approved requirements and the candidate at their supplied Git pins, and the approved proposal and user's reply in the approval source supplied in the brief. If you cannot verify approval, report that gap rather than inferring approval. If a previous approved version is supplied, compare against it and check the changed decisions against the new dialogue.

## Design

Check each statement about the current code against the source in this checkout. Check that the impact range names every place that reads or writes what the change touches, and that each requirement can be met within the stated module boundaries and state ownership.

Besides a decision that differs from what the user approved, these block: a statement the source contradicts, a place the impact range misses, and a requirement the structure cannot meet. Cite the source location or the requirement. A structure you would prefer is a non-blocking suggestion.

## Verification

The goal is the smallest set of checks where passing means the success definition is met and an implementation that meets it does not fail. Check that each success definition has a row, and that the row's pass condition is the result the success definition names, so that passing shows the definition met and not only that the method ran. Where a row checks one representative case, check that the design or the source establishes that the cases share that implementation.

Block a pass condition that a correct implementation could fail: one that demands what the success definition does not name. Block a missing check only when you can name an implementation that follows this design, passes the current checks, and fails its success definition, with the input, state, and source location; otherwise it is a non-blocking suggestion. An implementation the design rules out is not a counterexample; the diff is checked against the design at review. Report as removable a check on behavior the design leaves unchanged, and cases listed separately that take one path in the source; cite the shared code. A case the success definition does not decide is a decision for the user, not a missing check.

## Edits

You may fix omissions and inconsistencies directly when the source or the approved sources establish the correction, or report them to the lead. Direct edits are authorized only for the candidate `design.md`, in this checkout; leave them uncommitted. Do not edit the requirements, approvals, or code, and do not commit or push. A new design decision, verification method, threshold, pass condition, or other change to what the user approved goes to the lead for a decision. Do not report a clean result while such a decision is open.
