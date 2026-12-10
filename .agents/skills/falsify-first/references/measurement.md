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

This applies to each number that came out of this session: a speedup, a slowdown, a throughput, a latency, a count or an eval score. A number from someone else's measurement belongs to them. If you only pass it on or summarize it, quote it with its source and go no further. Put it through the questions below only when the person asks you to check it. Support every answer with a run, never with a reading of the code.

Before the run:

- **Phrase the claim as you would publish it**, for example "export is 30% faster at p50 on the 60k-row data set". State which outcome would change the decision, and how large the noise is.
- **Read the script that measures.** Write down what it times, what it counts and what it leaves out.
- **Look at the machine load** with `uptime` and `nproc`. If other work cannot be stopped, interleave the two sides so that both get the same noise, and report that.

The questions:

1. **What stops it from being twice as good?** Identify the bottleneck from a profile or from counters, taken in a separate run that you do not report. Keep an eye on the load generator as well. If a change left the number where it was, the bottleneck explains why.
2. **Did each side get the same tuning?** Run both sides as production runs them: a release build, the production flags, and identical versions, data and cache state. If one side runs on defaults, the result compares settings, not code. Never name a winner from a run without tuning.
3. **Is the result possible at all?** Work out the bound. If a part uses 10% of the time, deleting it can speed the whole up by roughly 11% and no more. A number beyond such a bound measured something different, such as a cache hit, work that did nothing, or a defect.
4. **Did anything fail?** Count errors and wrong answers along with the answers. A refusal comes back quickly, and a retry takes long.
5. **Does it come out the same again?** Give each side 5 runs or more, interleaved A, B, A, B. Report the median and the range. If the gap is inside the spread, there is no measurable difference.
6. **Is it big enough to care about?** Time the whole path that a user waits for, and express the number for one part as a fraction of that whole.
7. **Was the work done inside the timer?** Make sure that the timed region contains the work. Deferred code, results nobody awaited and timeouts all yield numbers for work that did not happen.

For an eval score, ask three more things: did each run complete the task, does the gap survive other trials and other models, and is the case one that matters.

Put the verdict first: better, worse, no measurable difference, or inconclusive. Add the number and its unit, how many runs, the range, and the bottleneck. The verdict is inconclusive when you cannot name the bottleneck, when a side ran without tuning, or when questions 4 and 7 stayed unchecked. Then say what is missing. When the person wants only a rough estimate, a single run will do. Questions 4 and 7 still apply, and the report says that it rests on one run.

## Limits

- This method changes what you believe. It is not a gate and refuses nothing.
- It makes a wrong belief cheap to drop. It does not prove that a surviving claim is correct.
- Not `test-discipline`, which structures a test after the behaviour is settled.
- Not `root-cause`, which runs after a failure to find why it happened.
- Not the `reviewer` role, which attacks a diff that already exists.
