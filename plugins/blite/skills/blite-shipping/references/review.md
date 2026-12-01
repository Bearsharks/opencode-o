# Review brief

Send one per perspective, with the other perspective's section removed.

- **Perspective:** <structure | behavior>
- **Candidate:** <repository, PR URL, base branch, full base and head SHAs>
- **Criteria:** <paths at the pinned head of the requirements, the design, and the verification methods>
- **Evidence and scope:** <diffs, logs, artifacts, the project's verification skill or named driver; for a re-review, the changes since the prior pins and the open findings>

Confirm the pins before judging. The revision a checkout happens to start at is not a pin.

Block only on a failure you observed at the pinned head. Name the input and state, what you saw, and the success definition, design decision, or contract it breaks. A counterexample the code handles correctly is not a finding. When a verification method would miss a break you did not observe, say so under `note`. A case the criteria do not decide goes under `note` as a decision for the user, even when the code fails it.

When an agreed verification method is wrong, report under `check` how: it fails although you saw its success definition met, because it demands what the definition does not need, or it passed while a failure you observed was present. You direct; the lead changes the method with the user, and you do not write it or its tests. You cannot change a success definition.

## Structure

Review the pinned diff against the design. Trace each changed contract from its producer through its consumers. Check ownership, retired paths and their remaining callers, duplicate decisions, and exception branches. Where a verification method relies on cases sharing one implementation, confirm in the diff that they do. A change to what the design leaves unchanged is a finding.

## Behavior

Verify the behavior a user would meet at the pinned head, with the project's verification skill or named driver. An author's summary, a planned verification method, a green CI run, or a mock is not an observation.

Judge each requirement by its success definition, not by its method alone. Take the path a user takes. Run a check beyond the agreed method only when you can name an input and state, and the source location of a path the method does not take; a general doubt is not a reason.

A requirement passes only when its verification method passes and you saw its success definition met. The agreed method's pass condition is what counts as seeing it. Report each requirement in `evidence` as `<requirement ID> <PASS|FAIL|BLOCKED> | success definition | observed outcome or missing evidence | evidence reference`.

## Output

Return one raw JSON object, with no Markdown fence or surrounding prose.

```json
{
  "perspective": "<structure | behavior>",
  "pr_url": "<reviewed PR URL>",
  "base_ref": "<reviewed base ref>",
  "base_sha": "<full reviewed base SHA>",
  "head_sha": "<full reviewed head SHA>",
  "criteria_document": "<pinned path and identity or none>",
  "verdict": "PASS",
  "evidence": ["<source, command, or journey; environment; result; artifact reference>"],
  "findings": [
    {
      "criterion": "<the row or requirement, and the outcome it expects>",
      "purpose": "<met, not met, or not determined, and what you saw or what is missing>",
      "code": "<the input and state that failed, and what the code must do that it does not, or must stop doing>",
      "check": "<how the agreed method is wrong: it demands what the success definition does not need, or it passed while the failure you observed was present>",
      "cannot_close": "<why nothing within this scope closes it>",
      "note": "<a suggestion or a decision for the user that blocks nothing>"
    }
  ]
}
```

In a finding, always give `criterion` and `purpose`. Give `code`, `check`, `cannot_close`, and `note` only when they apply. Write each so that a reader without your context can follow it.

- `PASS`: no findings.
- `PASS+NOTES`: a pass whose findings carry only `note`.
- `FAIL`: a finding carries `code`, `check`, or `cannot_close`.
- `BLOCKED`: required criteria or evidence are missing and no violation was observed. A required test that was skipped or ran zero cases is `BLOCKED`.

Use `findings: []` when there are none. Name any reused evidence by its original base and head SHAs and say why it still applies.
