# Description tuning

The description decides whether an agent loads the skill. Every agent pays for it on every turn, so a longer description costs every session. Tune it last, after the task cases pass.

## Rules

- Tune against the trigger prompts in `evals.yaml`. Never add a keyword that no prompt needs.
- Include near misses: prompts that share words with this skill but belong to another skill. A near miss proves that the description routes away from the wrong skill.
- When a trigger prompt fails, change the description, not the prompt. A prompt changed to pass measures nothing.
- Keep the form "Does X. Use when Y." Put the routing words in the "Use when" half.
- Report the rank-1 result before and after the change. `catalog lint` prints the rank-1 rate over all trigger prompts, and the trigger script prints how many prompts of this skill passed. Give both numbers, before and after.

## The routing gate

`uv run basicly catalog lint` checks routing against the trigger prompts of every skill. It costs no model call. Run it after each description change.

## The live trigger check

The trigger script runs real `claude -p` sessions and checks whether the agent called the `Skill` tool for this skill. Each prompt and run is one call, so it costs tokens and time. **Ask the user before you run it**, and say how many calls you plan.

Write the prompts to a JSON file:

```json
[
  {"prompt": "turn the release steps we just did into something I can reuse", "should_trigger": true},
  {"prompt": "vote on which of these two plans to take", "should_trigger": false}
]
```

Then run it with the project root as the working folder, against the built skill folder. The script is `${CLAUDE_SKILL_DIR}/scripts/trigger_check.py`, in the folder of this skill:

```sh
python3 -B -S ${CLAUDE_SKILL_DIR}/scripts/trigger_check.py .claude/skills/NAME prompts.json --runs 3 --timeout 60
```

- `--model` passes a model to `claude --model`.
- For each run, the script copies the skill under `.claude/skills/` with a new probe name, runs `claude -p`, and removes the copy afterwards, also when `claude` is missing, fails or times out.
- A failed run counts as a failed run, and the script prints a warning on stderr. It still exits 0.
- It prints JSON: one result per prompt and a summary with `total`, `passed` and `failed`.
- A prompt passes when more than half of its runs give the expected result.

A known limit: while the installed copy of the skill is also in `.claude/skills/`, the agent sees two entries with the same description. A call to the installed name counts as "not triggered", so the script can undercount. Read the counts as a lower limit, or move the installed copy aside for the run when the user agrees.

Run the same prompts before and after the change, with the same `--runs` and model, and compare the two summaries.
