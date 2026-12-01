---
name: blite-build
description: Implement agreed requirements with their agreed design and verification methods and deliver them as a ready PR at a pinned head. Defines what the code and the PR must satisfy before independent review.
disable-model-invocation: true
---

# Build and PR

The goal is an implementation whose verification methods pass because the success they check is met, delivered as a PR a reviewer can judge at one fixed head.

## Code

Preconditions: the requirements with their success definitions, the policies to keep or change, the agreed design, and the agreed verification method for each requirement.

Start an `impl` worker with the write scope and the agreed requirements, design, and verification methods.

Accept the implementation when each requirement's agreed verification method passes at the head and was observed to fail when the behavior is absent.

## PR

The PR is done when:

- its diff carries no noise (debug output, dead code, comments that restate the code) and its commits are small and ordered;
- the checks still pass at its head;
- it is ready for review, not a draft;
- its title is `type(scope): subject`;
- its body is under 40 lines with `## Why`, `## What changed`, and `## Verification`, and long evidence sits in a file or a PR comment linked from the body;
- its head is pinned as the code to be judged.
