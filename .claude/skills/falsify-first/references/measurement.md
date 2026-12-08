# Measurement

## A difference needs its baseline

A finding of the form "X is present where it should not be" is two claims. The second claim is that X is not already present by another route. Attack the second claim first. It is the cheaper kill, and it decides the severity.

Example: an e-mail address in a tracker file is not a new exposure when `git log --format='%ae' | sort -u` already shows it as a commit author.

## Exclude the instrument

When a probe counts the file that defines its vocabulary, the probe and the thing it checks share a step. Their agreement is then not a second derivation.

1. **Name the population and what defines it.** Exclude the definition: the gate's own module, the schema, the fixture, the test that lists the set.
2. **Run the probe again without the definition.** If the number moves, the agreement was the instrument that read itself.
3. **Split the hits by population before you report one total.** One number over two populations reads as evidence and is not.

## Pin the instrument and the tree

Two substitutions keep the population correct and make the number wrong:

- **The instrument was swapped.** Another lane can overwrite a script at a shared path between the write and the run. Keep an instrument where only you can write it.
- **The tree was wrong.** `uv run --project <worktree> pytest` from another directory selects the environment, not the tree. It collects the tests of the other tree. Run from inside the tree. Prove the tree with a control that only it can satisfy, such as a symbol, a file or a string that exists nowhere else.

Take the measurement again when it came from a shared path or an unpinned tree.

## Check a number this session produced

> Modified by basicly on 2026-12-08 from cursor/plugins pstack benchmark-checklist, principle-explain-the-number and principle-attack-the-premise at fed69df (MIT, Copyright (c) 2026 Lauren Tan, see `../LICENSE.txt`).

Use this for every number this session produced: a speedup, a regression, a throughput, a latency, a count or an eval result. A number that someone else measured is theirs. When you only report or summarize it, give it with its source and stop. Run these questions on it only when the person asks you to vet it. Answer each question with evidence from a run, not from reading the code.

Before you run:

- **Write the claim in the words you would ship**, for example "export is 30% faster at p50 on the 60k-row data set". Name the result that would change the decision, and the noise floor.
- **Read the measurement script.** Note what it times, counts and ignores.
- **Check the machine load** with `uptime` and `nproc`. When you cannot stop other work, alternate the sides so that both see the same noise, and say so.

The questions:

1. **Why not twice as good?** Name the limiter from a profile or counters taken in a run that you do not report. Watch the load generator too. When a change did not move the number, the limiter says why.
2. **Was each side tuned?** Run each side the way production runs it: release build, production flags, the same versions, data and cache state. A side on defaults compares configurations, not implementations. Do not pick a winner from an untuned run.
3. **Does it break a limit?** Do the arithmetic. Removing a part that takes 10% of the run can make the run at most about 11% faster. A result past a limit measured something else: a cache, a no-op or a bug.
4. **Did it fail?** Count failures and wrong outputs, not only outputs. Rejections are fast and retries are slow.
5. **Does it repeat?** Run each side at least 5 times, alternating A, B, A, B. Report the median and the range. A gap smaller than the spread is no measurable difference.
6. **Does it matter?** Measure the end-to-end path a user waits on, and give a part's number as its share of the whole.
7. **Did the work happen?** Confirm that the work ran inside the timed region. Lazy code, unawaited results and timeouts give numbers for work that never ran.

For an eval result, also ask whether every run did the task, whether the gap holds across trials and models, and whether the case matters.

Report the verdict first: better, worse, no measurable difference, or inconclusive. Give the number with its unit, the run count, the range and the limiter. Call it inconclusive when you cannot name the limiter, a side ran untuned, or you could not check questions 4 and 7, and name the gap. For a quick estimate that the person asked for, one run is enough, but still check questions 4 and 7 and say that it is one run.

## Limits

- This method changes what you believe. It is not a gate and refuses nothing.
- It makes a wrong belief cheap to drop. It does not prove that a surviving claim is correct.
- Not `test-discipline`, which structures a test after the behaviour is settled.
- Not `root-cause`, which runs after a failure to find why it happened.
- Not the `reviewer` role, which attacks a diff that already exists.
