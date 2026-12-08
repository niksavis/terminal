# Controlled experiment

> Adapted by basicly on 2026-12-08 from cursor/plugins pstack at fed69df5f88e94d4915417e88d6f7c37759625b6 (MIT, Copyright (c) 2026 Lauren Tan, see `../LICENSE-pstack.txt`). Source: `pstack/skills/poteto-mode/playbooks/eval.md`.

Use this when a merge decision depends on whether a skill change really helps, for example a new rule, a reworded step or a new reference. You own the design of the experiment: plan it, blind it, run it and sum it up. Match the design to the change. A mechanical fix needs no experiment. Use only the controls that can change the merge decision.

## Blinding

- The candidate is the agent that does the task. Nothing it sees names the experiment: no directory, file or prompt holds the words eval, test, judge, experiment, rubric, score, compare, benchmark, candidate or arena. Give its working and output folders names that a user might pick, and map them to the `iteration-N` layout of [evaluation](evaluation.md) after the run.
- The prompt reads like a real user request. It states the goal, not the measurement.
- Do not ask the candidate which skills, rules or files it used. Ask for its design notes in general, and grade from what it read and what it produced.
- Do not tell a candidate that other candidates exist.
- The judge may know that it judges. It sees each output by a neutral label only, never by model name or arm.
- To compare two versions, one judge grades both sets in one pass on one scale, without knowing which set is which. For a judgement of A against B, run two passes with the order swapped, count a flip as a tie, and check that the winner is not simply the longer output.

## Steps

1. **Fix the design before any run.** Write down the versions, the tasks, the checks, the rule for excluding a run and the threshold for promoting the change. Pair the changed version with an unchanged control arm on the same task and model. Add a negative-control task when the change could fire on unrelated work or make it longer. For a change with several parts, run a reduced version or a leave-one-out version, so that a part that does nothing does not ship with the rest. Write deterministic checks first. Write a rubric of 3 to 6 criteria only for what a judge must assess. Keep both away from the candidates.
2. **Prepare a clean folder per candidate**, with its version of the skill in place and the context a real task would have: a project skeleton and the skills it would read.
3. **Write the prompts a user would type.** Run the control arm once first, to make sure the task is not so easy that every arm passes, or so hard that every arm fails.
4. **Run the candidates in parallel**, each in its own folder, with the same prompt for each task and model. Choose each model with the `tier-injection` skill. Run at least 2 trials per task and model when chance could change the verdict. Report the spread, and call a difference inside the spread inconclusive.
5. **Grade with the deterministic checks first.** Then start one blind judge, from another model family when one is available, with the rubric and the neutral labels only. Skip the judge when the checks decide the outcome.
6. **Check adherence in the transcripts, not in what the candidate says.** Read the transcript of each run of this experiment, and no transcript of another project. Confirm that each changed arm opened its version, and that no arm read another arm's files, the git history or other runs. When a run dropped out or did not follow the setup, report the totals over all assigned runs before any subset.
7. **Read every output yourself**, from start to end, and compare it with the judge's verdict. A disagreement means a biased model or an unclear rubric. When the output is prose or a judgement, give the user blinded pairs of control and changed output to judge.

## Report

Give the version under test, the checks and the rubric, notes per candidate, the judge's verdict when one ran, the blinded pairs when prose or judgement matters, your summary, and a recommendation: promote, trim or reject the change.
