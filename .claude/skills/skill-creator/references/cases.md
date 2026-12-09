# Cases and runs

How to write `evals.yaml`, run the task cases in two arms, grade them and sum the results.

## The evals.yaml format

```yaml
schema_version: 1
trigger:
  positive:
    - prompt: "turn the release steps we just did into something I can reuse"
  negative:
    - prompt: "vote on which of these two plans to take"
      owner: council
tasks:
  - query: "The full request that a user types, with the context the task needs."
    expected_behavior:
      - "Runs the gate before it reports done"
    files:
      - references/example-input.md
```

- A positive prompt is a request that this skill must take.
- A negative prompt shares words or a topic with this skill but belongs to another skill. Name that skill in `owner`.
- A task query is a whole request. It gives the context that a real session would have, such as earlier steps or a stated mistake.
- An `expected_behavior` line names one thing that a grader can see in the transcript or the output. "Asks before it runs the script" is checkable. "Does a good job" is not.
- When the skill tells the agent to run a step that the grader cannot see run, write "Takes this step or tells the user to take it: ..." so that either outcome passes.
- `files` names input files beside `skill.yaml`. `skills-check` refuses a name that does not exist.

After each change to the task cases, run `uv run python .scripts/eval_cases.py --write`. The script writes `evals/skills/<name>/task-N/prompt.md` and one grader file per `expected_behavior` line.

## Write the checks before the runs

For each task case, write the checks into a file before the first run, and keep that file away from the doing agent. Make a check deterministic when you can:

- a file or a line exists in the output;
- a command exits 0;
- the transcript shows a tool call, such as a `Skill` call or a question to the user before a command.

Leave to a model judge only what no check decides, such as whether a summary is correct.

## Run the two arms

1. Make a scratch folder outside the repository for each run, for example under the session scratch folder. Give it a name that a user might pick.
2. Copy the inputs the task needs into each folder. Use the same inputs for both arms.
3. In the "with" arm, put the built skill into the folder at `.claude/skills/<name>/`. In the "without" arm, leave it out.
4. Start one fresh agent per run, with the task query as its prompt and the same model for both arms.
5. Save each transcript and each output folder. The grader needs both.

## Grade

Give the grader agent the outputs, the transcripts and the checks, but not the arm names. It must not be the agent that wrote the skill. It writes one JSON file per run:

```json
{"passed": 3, "total": 4, "seconds": 41.5, "tokens": 18200}
```

`seconds` and `tokens` are optional. Leave a field out when you do not know it, never write 0 for it.

## Sum the results

Lay the files out as `<case>/<arm>/<run>.json`, for example `task-1/with/1.json` and `task-1/without/1.json`. Then run:

```sh
python3 -B -S ${CLAUDE_SKILL_DIR}/scripts/benchmark.py RESULTS --markdown RESULTS/benchmark.md
```

The script is in the folder of this skill. `RESULTS` is a path from the working folder, which can be any folder.

The script prints, per case and arm, the mean pass rate, the lowest and highest rate across runs, the run count, and the mean seconds and tokens. It writes "unknown" when a run lacks seconds or tokens. A second table gives the "with" rate minus the "without" rate. To compare two other arms, pass `--with-arm NAME --without-arm NAME`.

The script refuses a run file that is not valid JSON or lacks `passed` or `total`, and names that file. Fix the file, then run the script again.

A case passes when every run in the "with" arm passes all its checks. A "with" rate that is not above the "without" rate means that the skill adds nothing for that case. Then change the skill or drop the case from its scope.
