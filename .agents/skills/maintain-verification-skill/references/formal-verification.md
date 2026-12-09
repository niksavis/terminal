# Formal verification upkeep

> Modified by basicly on 2026-12-08 from cursor/plugins pstack maintain-formal-verification-skill at fed69df5f88e94d4915417e88d6f7c37759625b6 (MIT, Copyright (c) 2026 Lauren Tan, see `LICENSE.txt` of the skill).

A formal check proves a property of what it describes. When the code changes and the verification does not, the check can keep passing while it describes code that no longer exists. That pass is the dangerous case, because it looks like a proof. This reference is the upkeep pass for a verify skill that runs a model checker, a prover or a code-level verifier against named code. It handles the changes that skipped that skill: merges, edits made without it, and drift across many commits.

## Outcomes

Give each check one outcome, and say which:

- **in sync:** no change since the last sync alters what the check describes, and the check passes.
- **updated:** the code changed, the verification now describes the new code, and the check passes.
- **bug:** the verification describes the current code, and the code breaks the property. This is a finding about the code, not drift.
- **blocked:** the check could not be brought back in line or could not run. Say exactly why.

A check can be both updated and bug: the update makes the verification describe the code again, and then the property fails on it.

## Edit scope

Edit only the verification: models, harnesses, property files and the verify skill itself. Never edit product code during a pass unless the person asks. When a property fails on the current code, do not weaken the property or the model to make it pass. Report the failure.

## Pass

1. **Find the checks.** Find the verify skill by what it does: a project skill that runs a verifier against named code. For each check, collect the property, the code it covers, the bounds and assumptions, the command and the sync commit. When no verify skill exists, stop and point to `create-verification-skill` and its formal verification reference. When the skill records no sync commit, use the last commit that changed the verification files, and say so.
2. **Run it as it is.** Run each check once before you change anything, and record the result. A pass here says only that the old description still holds. Do not decide whether a failure is drift or a bug until step 5.
3. **Read every change to covered code.** Diff the covered files from the sync commit to the current commit, and read each commit message. A covered function that was renamed, split or moved is still covered code. New code that writes the state that a check guards is covered too. Sort each change:
   - **No effect:** it does not alter anything that the verification describes. Check this against the model or harness, not against the commit message.
   - **The verification no longer describes the code:** one step is now two, a branch was added or removed, a check moved, a new path reaches the guarded state, or a value has a new range. The model or harness must change.
   - **The promise changed on purpose:** evidence in the change says so, such as the tests, the changelog or the commit message. The property must change, and you cite that evidence.
   - **The promise may be broken:** the code changed, and no evidence says that the promise changed. Treat a failure that follows as a bug candidate.
4. **Update from the code, not from the result.** Write the update from the code before you rerun. Do not shape it by what makes the check pass. Change a property only for a promise that changed on purpose, and write down the old wording, the new wording and the evidence. Keep the bounds unless the change makes them wrong. When you must reduce a bound, say so in the report.
5. **Rerun and judge each result.**
   - **Pass:** break the new code the way the property guards against, such as removing a new check or reordering a new step, and confirm that the check catches it. Then drop the break.
   - **Fail:** replay the counterexample against the real code, step by step. When a step cannot happen in the code, the verification is wrong: fix it, and say what was wrong. When every step can happen, it is a bug. Name the commit that introduced it, tell the counterexample as steps in the code's words, and state the harm in one sentence. File a tracker record for it, and keep any product fix out of this change.
6. **Update the verify skill.** Update the covered code, the commands, the bounds, the assumptions and the sync commit. Set the sync commit to the commit that you checked. Do not move it for a blocked check. Then follow the verify skill once as the next agent would.

## Report

For each check, give the outcome and the commits you read; what changed in the verification and why; the rerun result and the break that showed the check can still fail; each bug in plain words, with its harm and the commit that introduced it; and what the verification still does not cover. Say which failures were drift in the verification and which were bugs in the code. For a check that passed before the update and fails after it, say that the old pass was on a stale description.

Put the verification updates in a change of their own, separate from any product fix.
