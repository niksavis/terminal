# Decision package

The decide mode ends with one package for the person. The package is the first time the run asks the person anything. `scripts/package_check.py` checks the form.

```markdown
# Decision package: GOAL-ID

## Recommendation

What to do, and why, in two or three sentences.

- Action: the exact command or the exact edit, with its target.
- Fails when: the condition in which this alternative goes wrong, and how you would see it.

## Alternatives

### 1. SHORT NAME

- Action: the exact command or edit.
- Fails when: how it can fail.

## Dissent

Each minority vote of a council and each open swarm finding, with its source. When there was none, write `none` and name the vote or the review that had none.

## Proposed goal text

Leave this section out when the run proposes no new Destination or repository goal. Otherwise give the old text and the new text.

## Cost

- Tokens: the measured total, or unknown.
- Time: the wall time of the run, or unknown.
- Dispatches: each agent or skill run, its tier and its task.
```

## Rules

- One to three alternatives, each under its own `### N. NAME` heading.
- The recommendation and each alternative name an exact action and how it can fail.
- Name only a command that exists. Check it with its `--help` first. Write the edit in words when no command does it.
- The person answers `go` for the recommendation, or the number of an alternative.
- An unmeasured cost stays `unknown`. Never guess a number.
