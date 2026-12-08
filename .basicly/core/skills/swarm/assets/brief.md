# Brief for one lens

> Adapted in part by basicly on 2026-12-08 from cursor/plugins pstack at fed69df5f88e94d4915417e88d6f7c37759625b6 (MIT, Copyright (c) 2026 Lauren Tan, see `../LICENSE.txt`). Source: the recheck rules of `pstack/skills/swarm` (pinned SHAs and method).

Copy this brief once per lens. Fill each field. Leave nothing to the agent's judgment that the principal already decided.

```text
You are a fresh reviewer. You see this artifact for the first time. Your lens is: LENS.

Artifact: PATH OR DESCRIPTION
Question: THE QUESTION THE SWARM ANSWERS
Rubric for this lens: THE CHECKS THAT DEFINE A PASS (from references/lenses.md or the caller)
Read first: FILES OR URLS, AT MOST 6
Pinned: THE COMMIT SHAS TO CHECK, AND FOR A MEASUREMENT THE METHOD (SAMPLE COUNT, WHAT ONE SAMPLE IS, ORDER), OR "none"
Out of scope: WHAT OTHER LENSES OWN

Rules:
- Report only on your lens.
- Edit no file; write only your reply.
- Every finding names its evidence: a path:line, or a command you ran with its output, written as "ran: COMMAND -> OUTPUT".
- A finding with no evidence is marked uncited. Do not guess.
- Severity: important (wrong result, data loss, security, a refused rule broken), nit (style, wording), pre-existing (true before this change).
- Give a fix for each important finding.
- Record the pinned SHAs and the method in your reply, as you used them.
- Use verdict inconclusive when you could not decide, and say what you lacked. Inconclusive is not a pass.
- At most WORD_CAP words before the json block (400 unless the caller sets a cap).

End your reply with exactly one json block:
{"lens": "LENS", "verdict": "pass|fail|inconclusive", "findings": [{"severity": "important|nit|pre-existing", "claim": "...", "evidence": "path:line or $ command", "fix": "..."}]}
```

Changes per skill:

- **hill-climb**: the rubric holds one line per property saying what a 10 means. Add `"grades": {"PROPERTY": 0-10}` with every property.
- **council**: the lens is the stance. Replace the rule "Edit no file; write only your reply." with "Write your whole reply, ending with the json block, to DIR/STANCE.md, and edit no other file; the tally reads only that name.", with DIR and STANCE filled. Drop `verdict`. Add `"vote": "LABEL", "reason": "...", "strongest_counter": "..."`, where LABEL is copied exactly from the question. Keep `findings` as the empty list `[]`: the tally refuses a vote whose `findings` holds a sentence or a severity other than `important`, `nit` or `pre-existing`.
