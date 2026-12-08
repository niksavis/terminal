# Land only verified work

> Adapted by basicly on 2026-12-08 from cursor/plugins pstack at fed69df5f88e94d4915417e88d6f7c37759625b6 (MIT, Copyright (c) 2026 Lauren Tan, see `../LICENSE.txt`). Source: `pstack/skills/poteto-mode/playbooks/shipping.md` and `autopilot-full.md`.

Use this when one or more pull requests wait to land, alone or in a stack. A pull request lands only when a verdict from someone who did not write it covers the code that lands.

## What counts as a verdict

- The verdict comes from a session or agent that did not write the code. It runs the change the way a consumer does, and records PASS, PASS+NOTES or FAIL with `basicly tracker verdict`.
- Green CI and an approving bot review are not verdicts. Neither runs the change as a consumer would.
- A verdict covers one patch. Green CI covers one head. Every new head needs its own green CI.

## Check that an old verdict still covers the code

A rebase or a merge of main gives the branch a new head without failing any check. Before you trust a verdict given at an older head, compare the patches:

```sh
git diff "$(git merge-base origin/main VERDICT_SHA)" VERDICT_SHA | git patch-id --stable
git diff "$(git merge-base origin/main HEAD)" HEAD | git patch-id --stable
```

- The same patch id means the verdict still covers the code.
- A different patch id means the change itself moved. Get a new verdict on the new head, at least on the part that changed.
- When the patches differ only in tests, docs or lint configuration, a result still stands when what it ran builds the same at both heads. Name each difference and its files, so that a reader can check the call.

## Land a stack from the bottom

1. Walk up from the lowest pull request that is not merged. Stop at the first one without PASS or PASS+NOTES. The ones below it are the run that can land.
2. Merge the lowest one first, then the next, one at a time. A verified pull request above an unverified one waits.
3. Read the pull request back after the merge (`gh pr view N --json state,mergedAt,baseRefName`). A merge command can report success when a queue only queued it, and an armed auto-merge is not a merge.
4. Change no branch in the run while it lands, except the move of the next pull request onto the merge result. A rebase that needs a force-push is an ask-first action in this repository.
5. Stop at the top of the verified run. Landing more takes new verdicts.

## Block only for a problem you can show

Block a pull request for a failing run at its head, a failed gate, or a document line that the pull request made wrong. A problem that the base already had does not block, unless the pull request copies it or newly reaches it. Put everything else in a follow-up record.

## Before the merge

Fetch main and ask whether its new commits can affect the patch. Merge main and wait for CI when the code that would land was never tested, for example after a conflict, a file both sides changed, or a change to which checks run. Otherwise merge.

Report each pull request with its verdict and who gave it, what landed, how you confirmed it, and what the next one needs.
