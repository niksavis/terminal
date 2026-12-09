# Formal verification

> Modified by basicly on 2026-12-08 from cursor/plugins pstack create-formal-verification-skill at fed69df5f88e94d4915417e88d6f7c37759625b6 (MIT, Copyright (c) 2026 Lauren Tan, see `LICENSE.txt` of the skill).

A test checks the cases that someone thought to write. Formal verification checks every case in a stated scope: every order of steps in a model, every input up to a bound, or every input. Use it where a bug costs the most and tests reach the least. This reference finds that part of the repository, verifies one property of it, and writes a project-local verify skill that lets the next agent check a change against that property. Write that skill for an agent who reads it cold, in the middle of a change. The person must be able to trust the result without learning the verification language.

## Choose the target from the code

Answer from the codebase. Ask the person only what you cannot observe. When the person named an area or a bug, start there.

A good target is a promise that the code makes, where a break harms users and tests rarely reach the case that breaks it. Choose the strongest target in the repository, not the one that is easiest to verify.

## Let the question choose the tool

Pick the tool that answers the question at the lowest cost: a model checker, a proof assistant, an SMT-backed verifier or another tool.

- **Steps in a bad order** usually suit a model checker over a small model of the design. TLA+ is the default for that, in any language.
- **The code itself for every input,** such as memory safety, overflow or a data-structure invariant, usually suits a verifier that runs on the code.
- **No verifier for this language:** say so, and test the real code with generated inputs, not a hand-written model of the function.
- **A property that must hold at every size,** where a bound is not enough, can need a proof.

Prefer a tool that the developers of the repository can install and run, and tell the person why you chose it. Installing a verifier (TLC, Java, a prover) asks the person first.

## What makes it good

- **True to the code.** Every part of the model or proof points to code that a reviewer can open. One indivisible step in the verification is one indivisible step in the code. Names come from this repository.
- **Able to fail.** A check that you never saw fail proves nothing. Show each property failing on a broken variant of the code it guards, such as a removed check or a reordered step.
- **Findings stay findings.** When the current code breaks the property, report it with the counterexample in the code's terms. Do not weaken the property or the model until it passes. Do not change product code unless the person asks.
- **Honest about scope.** Say what is verified, under which bounds and assumptions, and what is left out. A pass covers the model or the bound, not the whole system.
- **Readable without the tool.** State the property and the harm in one plain sentence each. Tell a counterexample as a short sequence of steps in the code's words.
- **Cheap to rerun.** One command, a pinned tool version, and a run short enough that the next agent uses it on every relevant change.
- **Kept in step with the code.** Record which files and functions each check covers, and the commit at which you last confirmed that the verification describes them.

## Write the verify skill

Write a project-local skill with frontmatter that names the area and says when to use it. From the skill alone, the next agent must be able to tell whether a change touches the verified code, run the check, tell a real bug from a modeling error, and update the verification when a change is intended. Put the coverage record and the sync commit in the skill. Tell the next agent to move the sync commit forward only after it confirms that the verification describes the code at the new commit. Use the real commands, paths and nouns of this repository, and leave no placeholders.

## Prove it before you hand it over

Follow the generated skill once, as the next agent would, on a scratch change that breaks the property in the real code. It must catch the break. Then drop the scratch change and confirm that the check is back where it started: passing, or failing only on the findings that you report. A verify skill that never ran is a draft. When the skill misses the break or a step does not run, fix the skill or the verification, not the scratch change.

## Hand over

Tell the person what you verified, which tool you used and why, the bounds, what the check found in plain words, how to run it and what it does not cover. Suggest a second target only when you found a close one. For upkeep after later changes, point to `maintain-verification-skill` and its formal verification reference.
