# Decision trail

> Modified by basicly on 2026-12-08 from cursor/plugins pstack show-me-your-work at fed69df5f88e94d4915417e88d6f7c37759625b6 (MIT, Copyright (c) 2026 Lauren Tan, see `LICENSE.txt` of the skill). The trail lives in record comments, not in a separate file.

A long or unattended run leaves a trail that a reviewer can check after they come back. Write the trail as comments on the record that the run works on.

## A decision comment

Write one comment for each decision, in this order:

```text
[decision 2026-12-08T09:40Z phase] what you chose or did. Why: the reason in plain words. Evidence: commit 3a9f1c2. Result: tests pass.
```

- **Phase.** The part of the work, such as `frame`, `build` or `review`.
- **What.** One line about the choice or the action.
- **Why.** The reason, in plain words, not a label for a principle.
- **Evidence.** A pointer that someone can open: a commit id, a pull request number, `file:line`, a CI run id or a file path. Never a paragraph.
- **Result.** The outcome: `tests pass`, `reverted`, `open` or `inconclusive`.

Write a comment at a decision point: a fork you chose, a unit you finished with its check, a revert with its cause, a gate failure you fixed. Do not write one for each command.

## Start of a run

A run is one agent conversation, with its later turns and a summary of it. A new agent, a handover or a new chat starts a new run. When a run adds to a record that already has decision comments, read the last ones first. Its first comment has the phase `start`. That comment names the time range of the comments before it that this run did not write, and names this run, such as its session name.

## Rules

- **Never edit or remove a decision comment.** A wrong call gets a new comment that names the one it replaces.
- **Prefer evidence that a committed script makes** over a hand-made check.
- **Name a person by role or chosen pseudonym only.** The comments are shared with the record.

## Check the trail before you hand back

At the end of the run, compare this run's decision comments with what the run did:

- Every comment maps to a real decision or action.
- The evidence of every comment opens and shows what the comment claims.
- A fork, pivot or abandoned approach that shaped the work but has no comment is a gap. Add a comment for it.

Correct the trail, not the story. When a comment is wrong, add a comment with what happened and a pointer that opens. Do not check the comments of other runs, unless this run's work shows that one is wrong.

A reviewer on another model, such as a Codex agent, can read the trail and the run and list what the person should look at: weak evidence, a check claimed without proof, a risky choice or a gap. This review is optional.
