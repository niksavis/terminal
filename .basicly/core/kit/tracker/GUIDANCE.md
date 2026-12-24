---
name: work-tracker
description: Use the append-only work tracker as this repository's issue tracker. Use when a task plans work, chooses what to do next, files, refines or closes a record, or writes a commit that must name a record id.
---

# The work tracker

Before implementation after clone or pull, run the committed machine bootstrap:

```sh
uv run --no-project --python '>=3.14' python .basicly/tracker-bootstrap.py
```

It reuses a suitable tracker or provisions the pinned user tool with uv.
An explicit repository sandbox uses its committed bundle.
If setup or vault access fails, stop implementation and follow the named remedy.
Do not repeat repository migration or replace unrelated machine settings.

The tracker stores append-only work events.
With `.basicly-tracker.toml`, the private vault holds shared history for the configured project.
`.basicly/ledger` can be a frozen guard file. Never replace it with a directory.
Without vault configuration, `.basicly/ledger/` holds events committed with the code.
Commands print JSON. Vault claim, comment, sync and integrity commands use their native forms below.
`.basicly/kit/tracker/REFERENCE.md` lists every command with one example.

## Agent tools

The installed tracker includes an MCP server and the CLI.
MCP lets an agent discover tools and their input fields.
Run the server with an explicit repository root.

```sh
basicly-tracker mcp --repository REPOSITORY-ROOT
```

A repository sandbox uses its bundled script instead.

```sh
python3 .basicly/tracker.pyz mcp --repository REPOSITORY-ROOT
```

Print client registration before changing its settings.
The default scope is the user. Use `--scope project` for repository configuration.

```sh
basicly-tracker mcp-config --client codex --repository REPOSITORY-ROOT
```

Merge its server entry into the named destination and preserve unrelated settings.
Codex needs the generated `env_vars` field to forward tracker identity and state selection into MCP.
Use the same state location for the server and Git hooks.
The foreground launcher gives each new client a distinct tracker session.

```sh
basicly-tracker agent -- codex --no-daemon
```

Use `--no-daemon` to isolate Codex from an existing shared server.
Use the client's supported environment configuration for desktop or already-running servers.

Set `BASICLY_HOLDER` to your chosen holder name.
Set `BASICLY_TRACKER_SESSION` to your unique agent session before launching the server and Git hooks. When it is unset, the kit uses `ORCH_SESSION_ID`, `CODEX_THREAD_ID`, `COPILOT_AGENT_SESSION_ID` or `CLAUDE_CODE_SESSION_ID`, in that order, so a claim and the commit-msg hook of one Codex, Copilot or Claude Code session name the same session.
Use separate session values for concurrent agents.
Tools cannot change the repository, vault, project prefix or session identity.
Reconnect after changing tracker configuration.

Use `tracker_ready`, `tracker_show` and `tracker_create` to choose and shape work.
Use `tracker_review` before claiming larger work.
Only a settled successful `tracker_claim` authorizes work.
In vault mode, then use `tracker_update` to set `status` to `in_progress`.
Use `tracker_confirm` with observed evidence before `tracker_close`.
Read `isError`, `exit_code` and the complete tracker report after every call.
A queued write or pending claim does not prove canonical acceptance.

Vault CLI forms use the configured vault from the repository root.

```sh
python3 .basicly/kit/tracker/cli.py claim RECORD-ID
python3 .basicly/kit/tracker/cli.py update .basicly/ledger RECORD-ID --status in_progress
python3 .basicly/kit/tracker/cli.py comment RECORD-ID --text "What changed"
python3 .basicly/kit/tracker/cli.py sync
python3 .basicly/kit/tracker/cli.py fsck
```

## One task that you deliver now

Two commands do all tracker steps. No help call is needed.

```sh
python3 .basicly/kit/tracker/cli.py start .basicly/ledger --type task --title "Reject an empty name" \
  --why "An empty name makes a broken row." --check "When the name is empty, save shall raise ValueError."
python3 .basicly/kit/tracker/cli.py finish .basicly/ledger RECORD-ID --result "Ran 1 test: OK" -- python3 -m unittest test_save
```

`start` files the task, sets a missing id prefix and a missing pseudonym, and claims the task.
Run the check first. `finish` takes what it printed as `--result` and the command after `--`. It
records the evidence, closes the task, stages the ledger and prints the commit subject.

## Rules

- **Many people share this tracker. Never take a story that someone holds.** `ready` names
  the holder of each reserved story. `assign` and `claim` refuse a held story and name the
  holder; `--take` is for an agreed handover only.
- **Reserve a story before you plan it.** In ledger mode, run `assign` when you plan to
  work on a story, even days ahead, then commit and push the ledger. Others see a
  reservation only after they pull. Run `claim` when you start, and `unassign` when you
  drop it. In vault mode, use the canonical claim and inspect its settlement report.
- **Read `ready` before you propose work.** Take the top row that nobody holds. Do not
  invent a task.
- **Run `dor` before you build.** `ready` leaves out every record labelled `refine` or
  failing `dor`. `dor` names missing card fields and the evidence required by its review contract.
- **Criteria and requirements are fields.** Pass them as `--acceptance` and
  `--requirements`. A description that holds either heading is refused.
- **Confirm before completing.** Record actual results with `confirm`, then name the delivered
  outcome in `close --reason`. Use `--resolution cancelled` with an abandonment reason when
  work will not be built. Cancellation does not satisfy a dependency.
- **Put a finding on the record**, not in a code comment.
- **Name the record id in the commit message.** It is the only link from a change to its
  reason.
- **Claim a record before you change code for it.** The `commit-msg` hook refuses a commit
  that changes files outside the ledger unless you hold a record it names in progress (or
  closed). Filing and closing commits that touch only the ledger pass.
- **In ledger mode, stage the claim with its code.** The commit hook reads the Git index, not unsaved
  ledger changes. In a shared-ledger worktree, publish the claim on the base and update
  the lane from that committed base before committing its code.
  In vault mode, hooks check canonical claims. Keep the same session identity through the commit.
- **File what you notice.** A defect that you do not file is invisible to everyone else.

## Read

```sh
python3 .basicly/kit/tracker/cli.py ready .basicly/ledger        # workable now, ranked
python3 .basicly/kit/tracker/cli.py blocked .basicly/ledger      # waiting, and on what
python3 .basicly/kit/tracker/cli.py show .basicly/ledger <id>    # one record, its edges and dates
python3 .basicly/kit/tracker/cli.py dor .basicly/ledger <id>     # exit 0 shaped, exit 1 with what is missing
python3 .basicly/kit/tracker/cli.py ready .basicly/ledger --mine # the stories you hold
```

Use `show <ledger> <id> --view current` for current fields, all clarifications and
latest attributed summary handoffs. A handoff marked `[new facts]` immediately after
its session or model handoff marker stays in the current view alongside later notes.
Older summaries and process details remain accessible with
`--view history --snapshot <snapshot_identity>`. The selective view is recovery guidance,
not a complete original contract. Source loss is reported; a longer read cannot restore
text already truncated by its writer. Preserve decisions, blockers, evidence, process
ownership and next actions that cannot be derived; skip unchanged handover narration.

These stale-holder and fork-resolution rules apply to ledger mode.
A `holder` marked `stale` had no event for `stale_days` (14 by default); ask the holder
before you take it. A story marked `contested` was reserved by two people on different
branches; the two agree who keeps it, then run `resolve` to keep the current holder, or
`claim --take` to change it.

## Write

These directory forms describe ledger mode.
For vault claims and comments, use the native forms under Agent tools.
Create, update, review, confirm and close keep the `.basicly/ledger` argument in either mode.
Before your first claim, choose a pseudonym once with `git config basicly.holder PSEUDONYM`.
A claim without a pseudonym is refused, because the ledger must not record a real name.

```sh
python3 .basicly/kit/tracker/cli.py create .basicly/ledger --prefix <p> --title "<what>" \
    --description "<the trigger>" --acceptance "<how it is checked>" --requirements "<the standard>"
python3 .basicly/kit/tracker/cli.py assign .basicly/ledger <id>                 # reserve it for you
python3 .basicly/kit/tracker/cli.py claim .basicly/ledger <id>                  # reserve it and start
python3 .basicly/kit/tracker/cli.py unassign .basicly/ledger <id>               # give it back
python3 .basicly/kit/tracker/cli.py comment .basicly/ledger <id> "<what you learned>"
python3 .basicly/kit/tracker/cli.py dep .basicly/ledger <id> <the-id-it-waits-on>
python3 .basicly/kit/tracker/cli.py child .basicly/ledger <parent-id> --title "<a piece of it>"
python3 .basicly/kit/tracker/cli.py close .basicly/ledger <id> --reason "<what shipped, and the evidence>"
```

## Read only what you need

Use `search <ledger> <words>` first when you remember what was said, but not where. It
reads every project of the vault, open and closed, and prints at most ten hits with the
line that holds the words. A Codex or Copilot session searches its own project only, so
"nothing found" there says nothing about the other projects. Through MCP the tool is
`tracker_search`, and only Claude Code gets every project.

Use `list <ledger> --summary --query "<words>"` to search all current fields and
comment history without downloading that prose for every match. A match holds every word
or a longer word that starts with it, in any order. `--status` and
`--limit` still apply. Use `show <ledger> <id>` for the complete canonical record.
The board uses the same summaries and retrieves full detail when a card opens.
Its Show more action makes every result reachable; closed records remain searchable.

## Shape a record

A shaped record carries Context and Acceptance criteria, plus Requirements when needed:

1. **Context** in the description: under `## Context`, state the problem and intended
   outcome in plain language. Existing situation ("When…, I want…, so I can…") and persona
   ("As a…, I want…, so that…") formats remain supported; neither formula is required.
2. **Acceptance criteria** as `--acceptance`. Write one bullet per check: "When `<event>`, the
   `<system>` shall `<response>`."
3. **Requirements**, when distinct constraints apply, as `--requirements`. Do not repeat
   the context or acceptance criteria as filler. An explicit project template can require
   this field.

Context needs meaningful text; review judges whether it states the problem and outcome.
For a legacy trigger, each situation/persona, motivation/goal and outcome/benefit needs
text. Empty parts, punctuation alone, and placeholders such as `<outcome>`, `TODO`
or `TBD` cannot shape a trigger. Each criterion and requirement must be filled.

Capture a raw idea with `create --title` even when these parts are unknown. The reply names
what it owes. `ready` leaves it out, and `claim` refuses it until refinement fills the gaps.
One record is one change that a person can confirm.

`scaffold --type <type>` prints what a record of that type must carry. A `template.json`
beside the log adds sections (`extend`) or replaces them (`override`), for all records or
for one `issue_type`. A field named after a section, such as `--field risks="<text>"`,
satisfies it.

A record has one of six types: `task`, `bug`, `feature`, `chore`, `epic` or `research`. An
`epic` holds features, tasks, bugs, chores and research records. A `feature` holds tasks, bugs
and chores. A task, bug, chore or research record holds no children. `GET /api/v1` lists the
types as `record_types` and the allowed children as `child_types`.

## INVEST

The full review records these six qualities with `review --evidence`. It is required for
features, epics, research and records without an explicit compact type. A `task`, `bug` or
`chore` can use the compact checks-only review below. Existing full reviews remain valid
for these types too. Resolve a failed quality before claiming; the tracker checks recorded
evidence and cannot prove a rationale's semantic quality.

| Quality | Observable check | Action when it fails |
| --- | --- | --- |
| Independent | Read `show` and its dependencies. Can this change ship without an unfinished card? | Add a `dep` for real waiting work. Split coupled work with `child`. |
| Negotiable | Can the implementation change while the outcome and required standard stay true? | Discuss the constraint in a `comment`. Keep a required method only when the person confirms why. |
| Valuable | Does the outcome name an observable benefit to a person or system? | Ask who or what benefits. Keep the answer in the trigger. |
| Estimable | Can the agent name the scope, unknowns, and check from evidence it has read? | Record the missing fact in a `comment`. Leave `refine` until the fact is resolved. |
| Small | Does the card have one outcome that can be built and confirmed in one session? | Use `child` for each separately confirmable outcome. Preserve the parent intent. |
| Testable | Does each criterion name an input or event and an observable response? | Rewrite `--acceptance`. Name the demonstration or test and its expected result before building. |

For a feature, epic, research or untyped record, `dor`, `ready` and `claim` require a current
review and a planned check for every criterion. A `task`, `bug` or `chore` starts without a
review; it needs acceptance criteria.
The full form also requires the six rationales and actual same-card conversation references.
A compact review needs no conversation comment. A dependency can still keep a reviewed
card out of `ready`.

## Card, Conversation, Confirmation

Keep the card and confirmation linked. Record conversations when facts or decisions need them:

1. **Card:** capture the person's intent, then fill the trigger, acceptance criteria, and
   requirements with `update`. Run `show` to read the saved card. Keep scope and outcomes
   small enough to confirm independently.
2. **Conversation:** use `comment` for a question, its answer, an alternative, or an agreed
   constraint. Read the comments in `show` before rewriting intent. When a fact is missing,
   leave `refine` and ask the person. A saved comment records an answer; it does not grant
   permission or settle an unanswered question.
3. **Confirmation:** agree a command argv and expected result for every criterion before
   `claim`. After implementation, run those checks and exercise the result as a consumer.
   Use `confirm --evidence` to record each exact argv, its observed result and exit code 0.
   Close as completed only after every criterion is confirmed, with the delivered outcome
   in `--reason`. A comment alone does not satisfy completion confirmation.
4. **Replaced records:** `close ID --superseded-by RECORD-OR-TAG` closes a replaced record
   as cancelled. The close by landing evidence (`close --landed`) is retired; confirm a
   merged record and close it with `--reason`. A parent cannot close while a follow-up
   record that an earlier landing close opened is still open.

Read `show` first. Its `comment_log` gives each comment's `seq`; its `process` report gives
stored review and confirmation evidence. For an explicit `task`, `bug` or `chore`,
`review` accepts this compact JSON shape:

```json
{
  "checks": [{
    "criterion": "When a task is saved, show shall return its title.",
    "command": ["python3", "check_saved_title.py"],
    "expected": "The saved title appears in show."
  }]
}
```

A small task skips the review. A record is small when all three rules hold:

1. `issue_type` is `task`, `bug` or `chore`.
2. It carries `--field size=small`.
3. It has exactly one acceptance criterion.

A small record can be claimed once its Context and its one criterion are filled. Close
still needs `confirm` with one check: the criterion, the command that ran, the observed
result and exit code 0. No review plan has to match. When a rule breaks, `claim` refuses
and names the rule. Fix it, or clear the flag with `--field size=` and record a review.
Use `size=small` for one change that one check proves; split anything larger.

```sh
python3 .basicly/kit/tracker/cli.py create .basicly/ledger --prefix <p> --title "<what>" \
    --description "<a ## Context section>" --acceptance "<the one check>" \
    --field issue_type=bug --field size=small
```

The full shape remains available for every type and required for other types:

```json
{
  "invest": {
    "independent": "The save operation has no unfinished prerequisites.",
    "negotiable": "Storage may change while saved tasks remain readable.",
    "valuable": "A person can return to a captured task.",
    "estimable": "The existing save and show paths bound the change.",
    "small": "One saved title is the card's outcome.",
    "testable": "The saved title can be observed through show."
  },
  "conversation": [3],
  "checks": [{
    "criterion": "When a task is saved, show shall return its title.",
    "command": ["python3", "check_saved_title.py"],
    "expected": "The saved title appears in show."
  }]
}
```

Replace `3` with an actual same-card comment sequence and the check with your actual
criterion and planned argv. The tracker displays these commands; it does not execute them.
Every criterion must appear once. Pass the JSON as one argument:

```sh
python3 .basicly/kit/tracker/cli.py review .basicly/ledger <id> --evidence '<review JSON>'
python3 .basicly/kit/tracker/cli.py claim .basicly/ledger <id>
```

After running the agreed check, `confirm` takes the following shape. Record only output
you actually observed; preserve a failed result in a comment and keep the card open.
Canonical redaction markers may remain within meaningful observed text. A marker alone
or an unfinished placeholder cannot confirm a criterion.

```json
{
  "checks": [{
    "criterion": "When a task is saved, show shall return its title.",
    "command": ["python3", "check_saved_title.py"],
    "result": "The saved title appeared in show.",
    "exit_code": 0
  }]
}
```

```sh
python3 .basicly/kit/tracker/cli.py confirm .basicly/ledger <id> --evidence '<confirmation JSON>'
python3 .basicly/kit/tracker/cli.py close .basicly/ledger <id> --reason "Saved tasks can be read again."
python3 .basicly/kit/tracker/cli.py close .basicly/ledger <id> --resolution cancelled --reason "This work is no longer needed."
```

The tracker computes the review revision and generic writer identity itself. Editing the
title, trigger, criteria, requirements, type, dependency edges or a direct dependency
contract invalidates review and confirmation. Effective template headings and required
custom field values also bind the review. Record updated evidence before the next claim
or completed close. Holder
and status changes preserve the review. Existing closed history remains readable, while
legacy open cards need current evidence. `stats` reports closed dispositions separately.

## Refine a record

A person writes or edits a story, often in the served page. The page adds the label
`refine`. The record is not ready to build until an agent does a refinement pass:

1. Run `refine` to list the open records that carry the label or fail `dor`.
2. For each record, read it with `show` and rewrite it with `update`: the trigger, the
   acceptance criteria, the requirements, the type, the priority and the `dep` edges.
3. Record `review` evidence, then run `dor`. When it passes, remove the label with
   `update <id> --remove-label refine`. Editing the reviewed fields requires a new review
   before removing the label.

Only an agent removes the label, and only when nothing is owed. The kit reads the writer
class from `BR_AGENT_NAME` (set it to your agent's name), from the session id of Codex or
Copilot, from `AI_AGENT`, or from `CLAUDECODE=1`. A person's attempt is refused. While a record carries the label or fails
`dor`, `claim` and `update --status in_progress` are refused; `assign` still reserves it.

Keep the intent of the person. When the intent is unclear, add a comment with the question
and leave the label on.

## What it refuses

Ledger admission refusals exit 1 and name their cause.
Vault protocol commands retain their native exit codes and settlement reports.
A pending claim can remain queued without granting ownership. Inspect its report before retrying.
The tracker refuses:

- a record id that the ledger does not hold, and an edge that makes a cycle;
- a status outside `open`, `in_progress`, `blocked`, `deferred`, `closed`;
- a type outside the six, and a parent and child whose types the hierarchy does not allow;
- a priority outside 0 (critical) to 4 (backlog), and a `close` without `--reason`;
- a field that no code reads, an import-history field, or a derived date. `fields` prints
  each field, its role and its reader;
- a directory that is not a ledger, and a malformed `template.json`;
- `claim` or a move to `in_progress` on a record that carries `refine` or fails `dor`, and
  a person's removal of `refine`;
- a code commit that names no record you hold in progress.

## Show a person the state

```sh
python3 .basicly/kit/tracker/cli.py board .basicly/ledger --out tracker-board.html
```

`board` writes one static page. The optional board kit serves a live page and an HTTP API
where a person reads, creates and edits records: see the `tracker-board` skill.

## Merges and the log

These shard and Git rules apply only to ledger mode.
Vault writes queue outside the project. Run `sync` to share them and inspect the result.
Never compact or edit the frozen guard or archive.

- A write appends to `pending-<branch>.jsonl`, and `merge=union` in `.gitattributes` keeps
  both sides of a merge. A branch name that is not a plain file name, such as one with a
  slash, a name that already ends like a hashed name, and a detached head get a short
  hash, so two branches never share a file. A merge needs nothing from you. If a merge conflicts on the log,
  run `basicly-tracker status`: the attribute is missing.
- `fsck` checks the log: exit 0 clean, 1 stale derivative, 2 broken. Two writers on one
  record are a warning. When they set one value differently, `fsck` names both values:
  keep the current one with `resolve`, or choose with `update`. Never edit a line.
- `compact` folds the shards into the trunk log. Run it on the default branch as its own
  pull request. Use `init --fold-on-merge` only where one writer pushes straight to the
  default branch, because two pull requests that each carry a fold conflict.
- An event's `actor` is `agent:<name>` or `operator`. It never names a person. To find the
  person, ask git: `git log -S'<record-id>' -- .basicly/ledger`.
