# Fix contract

> Adapted by basicly on 2026-12-08 from cursor/plugins pstack at fed69df5f88e94d4915417e88d6f7c37759625b6 (MIT, Copyright (c) 2026 Lauren Tan, see `../LICENSE.txt`). Source: `pstack/skills/poteto-mode/playbooks/bug-fix.md`.

Give this contract with the chain to `repair-in-place` or to the owner who fixes the cause. Every line that ships traces to runtime evidence from the chain.

1. **Fix at the cause the chain names.** Ship the smallest change that the evidence justifies. A change that "might help" is a hypothesis, and it does not ship. A guard, retry or check inside a test, gate, hook or CI file is a gate: removing or narrowing it is an ask-first change that needs a council decision.
2. **Take back what a refuted hypothesis added.** When evidence refutes a hypothesis, remove the change it motivated with a new edit. Discarding uncommitted work (`git restore`, `git checkout -- <path>`, `git reset --hard`) stays an ask-first action.
3. **Show the reproduction fail before the fix.** Follow the regression-test-first steps of `test-discipline`: a test, or the closest check that runs, fails before the fix for the expected reason and passes after it.
4. **Verify on the same surface.** The original reproduction now passes, on the surface where it failed. An inconclusive run, or a pass on another surface, is not a pass: report it as such. A unit test shows how a branch behaves, not that the bug is gone.
5. **Report** what was broken, the root cause, the fix and how you verified it. Paste the failing output and then the passing output of the same reproduction, as printed.
