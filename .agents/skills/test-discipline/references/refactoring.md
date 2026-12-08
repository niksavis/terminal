# Refactoring against a pinned contract

> Adapted by basicly on 2026-12-08 from cursor/plugins pstack at fed69df5f88e94d4915417e88d6f7c37759625b6 (MIT, Copyright (c) 2026 Lauren Tan, see `../LICENSE.txt`). Source: the refactoring playbook in `pstack/skills/poteto-mode/playbooks/refactoring.md`.

A refactor changes the structure and keeps the behaviour. A feature adds behaviour and a bug fix corrects it. When the cleanup finds a missing feature or a real bug, split it out. Ship the structural change first against the pinned contract.

## Steps

1. **Pin the behaviour first.** Trace the code you will move and learn its contract. Then write a characterization test, a snapshot or an equivalence harness that records the current behaviour. A type check and a lint are not a pin. When the area has no tests, write the pin before you move anything.
2. **Name the structure that is missing.** Keep plain code when its shape is already clear and local. A reshape must remove branches or invalid states, not add layers.
3. **Name the target shape.** State the module layout, the types and the call graph that you would build today. When the target crosses a function boundary, ask the `architect` agent for the shape first.
4. **Remove before you add.** Delete dead code, fold wrappers that have one caller, drop duplicate validation and remove orphan references before you add the new shape. Ship the smallest change that reaches the target. Revert a cleanup that only "might help".
5. **Move in small steps that keep the pin green.** When you reshape an interface, move every caller and delete the old interface in the same change. Keep no compatibility shim and no parallel old and new path. Check each rename against the files: a rename often misses uses in strings, prose and back-references. Look at what the tests patch before you move a seam (see [test controls](test-controls.md)).
6. **Prove that the behaviour did not change** on the real artifact, not only that it compiles. For a large reshape, run an equivalence check: a script that compares old and new output, or a recorded baseline that you replay against the new code.
7. **Keep the change only when it helps the reader.** If the diff does not make some code easier to read, revert it.
8. **Commit in small ordered steps.** First the removal, then the reshape, then any follow-up cleanup. Each commit keeps the pin green.

## Report

The structure that changed, the pin that held it, the proof of equal behaviour, what is easier to read now, and what shipped and what you reverted. A refactor adds no behaviour.
