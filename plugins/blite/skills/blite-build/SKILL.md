---
name: blite-build
description: Implement agreed requirements with their agreed design and verification methods and deliver them as a ready PR at a pinned head. Defines what the code and the PR must satisfy before independent review.
disable-model-invocation: true
---

# Build and PR

The goal is an implementation whose verification methods pass because the success they check is met, delivered as a PR a reviewer can judge at one fixed head.

## Code

Preconditions: the requirements with their success definitions, the policies the work changes or removes, the agreed design, and the agreed verification method for each requirement.

Start an `impl` worker with the write scope and the agreed requirements, design, and verification methods. End the brief with `Follow <absolute path of this skill>/references/build-worker.md.` The worker's instructions are in that file; you do not need to read it.

Accept the implementation when the worker's report shows each requirement's agreed verification method passing at the head and failing when the behavior is absent.

## PR

Ask the same worker for the PR. Accept it when the worker returns its URL and the pinned head SHA at which the checks passed.
