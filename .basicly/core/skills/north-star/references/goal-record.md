# Goal record

The goal record is one tracker record. Its body holds the seven sections below as level-2 headings, with these exact names, each once. `scripts/align.py --shape-only` checks the shape. [Sample goal](../assets/sample-goal.md) is a filled example.

| Section | Rule |
| --- | --- |
| Destination | The goal sentence first. Then one numbered line per metric, most important first. Each metric names how it is measured and its target. Must not be empty. |
| Repository goals | One line per goal area: `- REPO: GOAL (anchor: EPIC-ID)`. Exactly one anchor epic per line, and each anchor on one line only. A repository with two goal areas has two lines. Must not be empty. |
| Principles | Each principle decides a real choice. Must not be empty. |
| Person's words | The words of the person, copied without a change, one quote per `>` line. Each quote ends with its UTC time, such as `(2026-12-01 09:30 UTC)`. |
| Decisions so far | One line per closed decision child, its id first. Write `- none` when there is none. |
| Open questions | One line per open decision child, its id first. Write `- none` when there is none. |
| Out of scope | What the goal does not cover. Must not be empty. |

## What may change without the person

- **Without the person's go:** new decision children, and the Decisions so far and Open questions sections.
- **Only with the person's go:** the Destination and each repository goal. Put the proposed text in the decision package.

The goal record never closes while the goal stands. A new goal is a new record. The old record then closes with a link to the new one.

## Ready records and anchors

`scripts/align.py` takes the goal record and one ready set per repository, also when the repository has more than one goal area. It sorts each ready record into one class:

| Class | Meaning |
| --- | --- |
| `under-anchor` | The anchor epic of its repository is a parent, or a parent of a parent, of the record. When two anchors are above it, the nearest one counts it. |
| `anchor` | The record is the anchor epic itself. It does not count as ready work. |
| `goal-record` | The record is the goal record or one of its decision children. |
| `orphan` | None of the above. The record serves no repository goal. |

An anchor with no `under-anchor` record is an empty anchor. The script exits 1 when it finds an orphan or an empty anchor. It exits 2 when the goal record has the wrong shape, a repository of the goal has no ready set, an input names a repository the goal does not name, or an input file is not a list of records.

The script finds the parent of a record in two ways. The record list (`--records`, the JSON of the tracker `list --summary` command) holds a `parent-child` link for each child. When a record has a link, the link wins, because a record can move to a new parent and keep its id. When it has none, a dotted id names its parent: `shop-a1b2.3` is under `shop-a1b2`. The script follows parents up to the top.
