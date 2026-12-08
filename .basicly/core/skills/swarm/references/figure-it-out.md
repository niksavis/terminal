# Design the playbook for large work

> Adapted by basicly on 2026-12-08 from cursor/plugins pstack at fed69df5f88e94d4915417e88d6f7c37759625b6 (MIT, Copyright (c) 2026 Lauren Tan, see `../LICENSE.txt`). Source: `pstack/skills/figure-it-out`.

Use this when no narrower skill fits: a large migration, an ambitious change in several parts, or work that a person reviews after stepping away. Before any code, design the workflow: phases that scale the rigor to the task, run each unit as an experiment, and leave a decision trail that a person can audit.

## 1. Frame

Do not start until you can state:

- The definition of done as a statement a run can prove false.
- The scope in rough units and effort, and the blockers you found.
- The rigor level, set high. A change that is hard to undo, or that reaches far, gets more gates. A small step that is easy to undo gets fewer. Rigor means gates and artifacts, not "try harder".

Show the framing and the tradeoffs before a long run. Reversible work goes on, but a run of several hours gets one checkpoint with the person.

## 2. Design the workflow

- Split the work into units that can each land alone (`decompose-plan`). Put the riskiest unknown first. Build the scaffold and the checks before the features.
- Build the verification harness before the work, with a baseline from the state before the change, so each check reads "old value against new value".
- For a design decision that is hard to undo, ask the `architect` agent for the shape. Skip it for mechanical work whose shape is already clear.
- Fan out only across clean seams, and give each worker its own worktree or branch.
- Write the phase list down. It is what the person reviews.

## 3. Run the loop

Each unit is an experiment. State the hypothesis, make the smallest change, measure it against the definition of done on the real artifact, keep it when it moved forward and revert it when it did not. Verify each unit before you start the next.

- Verify by looking at the artifact itself, not at a report about it. When a check passes too easily, suspect the check before the system.
- Pair delegated work with a judge. When a worker games the gate, reset and tighten the contract. When the gate is wrong, fix the gate in its own change.
- A verdict is **verified**, **not verified** or **inconclusive**. Inconclusive is not a pass. Do not hide a negative result.

## 4. Keep the decision trail

Record each decision and each result on the tracker record as the step lands, not at the end. For large work, commit the trail so that the reviewer reads it in the pull request.

## 5. Verify and hand back

Check the whole result against the definition of done on the real product, not only the harness. Turn a correction that came back more than once into a gate, a lint rule, a check or a script.

Report the playbook you designed, the rigor level and why, where the decision trail is, what is verified against the definition of done, and what is still open.
