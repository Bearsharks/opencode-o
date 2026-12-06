# Plan review brief

The plan's goal is, for each requirement, the most efficient verification method that holds in both directions: passing means the success definition is met, and meeting the success definition means passing. Find only whether a better method exists. Read the skill, the candidate, and the user's words in the supplied dialogue, which tell what each success definition must show. Check what each verification relies on against the source in this checkout.

For each requirement, ask:

1. Can the method pass while the success definition is unmet? Count only implementations that follow the candidate's design, and name the input, state, and source location.
2. Can it fail while the success definition is met? That is a pass condition demanding what the success definition does not say.
3. Is there a smaller or cheaper method for which 1 and 2 are still no? A check whose removal lets no design-following implementation pass with its success definition unmet is excess; so is a check of behavior the change leaves as it is, and separate checks of cases that share one code path. A design change that makes a failing case impossible beats a check that covers it.

Judge nothing else: not the requirements, the policies, or the design, except where they change what the verification must be. Do not edit any file.

## Answer

One line per requirement: `<F-ID> OK`, or `<F-ID> PROPOSE` followed by the method you would use instead, why it holds in both directions, and the source locations it rests on.
