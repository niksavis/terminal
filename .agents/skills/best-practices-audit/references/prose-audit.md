# Prose audit

Use this procedure when the audit asks whether the instruction text in scope earns its place. The scope is the repository root, or the files and folders that the person names. The audit-only and remediation scopes of the skill apply here too.

## 1. List and classify

List every file in scope that agents read as plain text: `AGENTS.md`, `CLAUDE.md`, `.claude/rules/*.md`, skills, agent prompts, and architecture or design documents. For more than one file, record the bytes of each file and the total, before and after the edits. Measure the projected file. Edit only the catalog source, then build.

Classify each claim, not each file:

| Class | Meaning |
| --- | --- |
| Restates | The code, a type, a package script or an existing check already says it |
| Enforceable | A type, a lint, a test or a gate could refuse the violation |
| Judgment | No check can decide it |
| Guardrail | A Never, Ask-first, security, operations or policy rule |

A claim that fits Guardrail and another class is a Guardrail. Step 2, item 3, decides it.

In audit-only, report each claim with its class, `path:line` and the check that enforces it or could enforce it. Then stop.

## 2. Enforce first, then remove dead text

This step needs remediation scope. Use `correct` for each enforceable claim.

1. Remove a claim that restates the code, a type, a script or a check that already refuses the violation. Cite that check.
2. For an enforceable claim, propose the type, lint, test or gate whose error names the fix. A new gate, hook or CI change is an ask-first action. Prove that the new check fails on a real violation, and land it, before you remove the claim. Then remove the claim completely. Do not keep a copy beside the check.
3. Keep every guardrail until a check that enforces it exists and has failed on a real violation. A sketch of code that you did not read or run is no proof.
4. This procedure removes text, not checks. Removing, narrowing or waiving a test, gate or hook is an ask-first change that needs a council decision. A sentence that a test pins stays until that test changes in the same reviewed change.
5. Keep always-on files to the claims that no check can catch. Move a judgment for one task to an on-demand skill or a path-scoped rule, not into an always-on file.

When no text survives step 2, or one short file keeps only guardrails, stop and report briefly. Do not run step 3. When you pruned several files and judgment claims survive, end with a pointer to step 3. Do not write a plan that you did not run.

## 3. Test the surviving text by ablation

Each arm runs live model sessions. Run this step only when the remediation authorization covers that spend, or after approval. Follow [controlled experiment](../../skill-creator/references/controlled-experiment.md) of `skill-creator` for blinding, the control arm, preregistered checks and the transcript check.

1. Choose one or two real tasks of this repository that are typical of its work. Give each task an objective rubric and an automated check, such as a test or a probe script.
2. Write down the prune rule before any arm runs. Example: drop the bigger set of text unless its median score is 2 or more points above the median of the smaller set and no probe failed.
3. Give each arm 3 fresh, isolated runs. The commits of the arms are clean, and only the tested text differs between them:
   - Arm A keeps every current instruction and skill.
   - Arm B has only the instructions for the domain of the task.
   - Arm C has the minimal root instructions, with no skill and no other document.
   - Every arm keeps the guardrails.
4. Read the transcript of each run. Separate the files that the agent opened from the files that were only in its system prompt. Flag each run that read across arms, for example in git history, in sibling branches, or in other runs or their output.
5. Grade only the blinded diffs and the built artifacts. Remove branch names, commit ids and agent notes first. Score with the automated checks, then with a separate judge. A judge from another vendor is optional. For a comparison of two outputs, swap their order across two passes.

## 4. Report and prune

1. Report arms A, B and C in a table: median, spread between runs, probe pass rate, and bytes before and after.
2. List each document and skill that no run opened, each leak or blinding defect, and each case where more text helped or hurt.
3. Remove each document, rule or skill text that fails the preregistered prune rule. Do not argue to keep text that missed the bar. A guardrail is outside the prune rule. Remove a whole file or skill only when the authorized scope names it.
4. For each failure that repeats across runs, propose a test, type or lint with `correct`, not new text.
