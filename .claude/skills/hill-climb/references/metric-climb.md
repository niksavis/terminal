# Metric climb

> Adapted by basicly on 2026-12-08 from cursor/plugins pstack at fed69df5f88e94d4915417e88d6f7c37759625b6 (MIT, Copyright (c) 2026 Lauren Tan, see `../LICENSE.txt`). Source: `pstack/skills/poteto-mode/playbooks/hillclimb.md`, with the performance mantras from `playbooks/perf-issue.md`.

Use this mode when one measured number decides "better", for example run time, memory, size or an error count, and the climb changes code. The graded rounds of the main steps do not apply. You own the metric and the integrity of the experiment. Subagents make the attempts. You review each diff and each measurement.

The core rule: one change, one measurement, then keep or revert. Do not stack changes that were not measured. Do not claim a gain from reading the code.

## Steps

1. **Ground the case.** Trace the target and name the workload dimensions that can move the result: data size, history, state, concurrency. Pick a case that reproduces the complaint. If no case reproduces it, fix the reproduction first and do not climb. Then fix one metric, the direction that counts as better, and a stop predicate that pairs a target with a minimum number of attempts, for example "at least 50% better than the baseline and at least 10 attempts". The minimum keeps a lucky early gain from ending the run. Use the user's numbers when given. Otherwise agree them with the user before step 2.
2. **Build and freeze the harness.** Run contrasting realistic workloads. The target case must show the symptom, and the easier cases must separate from it. If the harness cannot tell them apart, change the workload or the metric. The harness prints its error count and a count of the work done, so that a run that did less work cannot pass as faster. Then freeze it: one repeatable command prints the metric as the median of N runs. Record the noise as a number from the baseline runs: the largest minus the smallest of the N runs, or a stated spread. Choose N so that the noise is smaller than the gain you look for. Record the baseline, the noise and one green run of the regression gate before any change. The regression gate is the tests that must keep passing.
3. **Open the decision log.** Keep `decision.tsv` in the session scratchpad, outside the repository. One row per attempt: id, hypothesis, change, before, after, delta, tests, verdict (kept or reverted), note. Read it before each attempt.
4. **Ground each hypothesis.** Each hypothesis names a mechanism from the trace of step 1, for example "move X off the start-up path because it blocks the first render". "Try caching something" is not a hypothesis. For a speed or resource metric, try the performance mantras in this order, cheapest first:
   1. Do not do it: stop work whose result nothing uses.
   2. Do it, but do not do it again.
   3. Do it less.
   4. Do it later.
   5. Do it when the user is not waiting.
   6. Do it concurrently.
   7. Do it cheaper.
5. **Run one attempt per iteration.**
   - Give the change to a subagent with a tight scope. Choose its model with the `tier-injection` skill. Review the diff. Do not type it yourself. When several independent hypotheses are open, give each to its own subagent in its own worktree (the `worktree-isolation` skill).
   - Measure before and after with the frozen harness, and run the regression gate.
   - An attempt does not change the harness, the baseline, the regression tests or any gate. A climb that needs such a change stops and asks the user. A change to a gate is an ask-first change that needs a council decision.
   - Keep the change only when its delta is larger than the recorded noise and the gate stays green. Otherwise drop the attempt worktree, or undo the change with a new edit. A change that "might help" is dropped.
   - Make one commit per kept change, and stage only the files it changed (`git add <files>`, not `-A`). Write the row in the log for every attempt, kept or reverted.
   - Finish the check of one attempt before the next attempt starts.
6. **Push past the first plateau.** After several reverts in a row, change the category of hypothesis, combine near misses, read the source again, or try a larger change before you conclude. Correctness and simplicity come before the number. Undo a gain that breaks behaviour with a new edit, and keep a simplification that holds the number.
7. **Stop** when the predicate is met, or when the ideas left are marginal and not worth their cost. Do not relax the predicate to meet it. Do not stop while cheap hypotheses remain untried. If you are stuck, report it to the user.
8. **Deliver** the kept commits, in the order they landed, as one pull request on the tracker record of the climb.

## Report

Give the metric and the target, the baseline and the final value with the percent change, the attempts run (kept and reverted), one line per kept change, the path of `decision.tsv`, and the best idea to try next.
