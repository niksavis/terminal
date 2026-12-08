# Interrogate mode

> Adapted by basicly on 2026-12-08 from cursor/plugins pstack at fed69df5f88e94d4915417e88d6f7c37759625b6 (MIT, Copyright (c) 2026 Lauren Tan, see `../LICENSE.txt`). Source: `pstack/skills/interrogate`.

Use this mode for "interrogate", "adversarial review", "challenge this", "stress test this" or "find blind spots". Adversaries try to break a change or a design. A finding survives only when a run proves it. Report the findings. Do not apply fixes.

## Frame

The scope is what the principal names. Otherwise it is the branch diff from its merge base with the base branch, with the uncommitted changes. State the intent in your own words, from the principal's message, the commits and the pull request description. Ask the principal when the intent is unclear.

## Fan out

Use the swarm steps with these changes:

- Each lens is an adversary with its own angle of attack, such as inputs, concurrency, failure paths, configuration or callers.
- Give each adversary its own scratch folder or worktree, and copy the uncommitted changes into it.
- Give each adversary the scope, the intent and this brief:

> Break this change. Prove each finding with a run against the real code: a failing test, a script that reproduces it, or command output that shows the wrong behavior. For a design or a plan, run a prototype or probe the current tree. Keep each reproduction in your own folder. Report each finding with a title, the exact command, the output it printed, and the output the intent requires. Leave out anything you did not run, such as style, naming, structure, and risks that need a future change to matter. No findings is a valid result.

## Verify

Rerun the command of each finding yourself, or have a fresh agent rerun it. Keep a finding when the output shows the failure and the failure breaks the intent. Drop the rest. Merge findings that share one root cause. Every verified finding stays in the report, whichever adversary found it.

## Report

- **Intent:** the restatement.
- **Findings:** for each verified finding, the command, its output, how it breaks the intent, and the adversaries that found it. Say "no verified findings" when none survive.
- **Dropped:** for each adversary, how many findings were dropped and why.
