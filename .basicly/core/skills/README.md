# basicly skill collection

This directory is the source-of-truth skill catalog for coding-agent enablement.

- Source shape: `.basicly/core/skills/<skill-name>/skill.yaml`
- Projection command: `PYTHONPATH=src uv run python -m basicly.cli skills-build`
- Default projection root: `.claude/skills`

## Catalog skills

Every source in this directory, with its own routing fields — generated and gated by
`.scripts/docs_claims.py`. A technologies-tagged source ships only to a repo that
selects that tag (`[catalog] technologies` in `basicly.toml`), so this is the catalog,
not the projection of any one consumer. A user-invoked source carries no description
field: every skill root advertises its first body paragraph instead.

<!-- docs-claims:begin catalog-skills -->

| Skill | Invocation | Technologies | Description |
| --- | --- | --- | --- |
| `agent-mail` | `model` | any | Lets local coding agents exchange messages and take locks through a shared mailbox folder. Use for a Codex session and another session that cannot message each other directly. |
| `best-practices-audit` | `model` | any | Audits skills, instructions, hooks, agents and permissions against the newest vendor docs, and prunes instruction prose that a check could enforce. Use after a Claude Code release, or when asked if the harness still follows Anthropic guidance. |
| `blast-radius` | `model` | any | Finds what a change can break outside its diff and proves the fact that keeps it safe. Use after the diff exists, or to get its blast radius. |
| `catalog-authoring` | `model` | any | Authors catalog sources in YAML (fragments, output styles, skill.yaml) and projects them. Use before editing a generated file such as SKILL.md, CLAUDE.md or AGENTS.md, or when adding a fragment or output style. |
| `clean-room` | `model` | any | Brings an idea from another project into this repository without its words: source facts, a fit test, a requirement list, a separate writer and a similarity scan. Use when a task adopts, ports or adapts a skill, prompt, method, checklist, document or code idea from outside. |
| `cli-tools` | `model` | any | Picks the shell tool: rg, fd, jq, yq, uv. Use to find files that mention a word, list files, read a JSON or YAML field, call HTTP or replace text. |
| `conventional-commits` | `model` | any | Writes a commit subject that passes the hooks: type, scope, breaking-change marker, record id. Use for a commit message or after a hook refused one. |
| `correct` | `model` | any | Makes a repeated agent mistake impossible with a type, lint or check, or else a rule. Use when the principal corrects the same mistake again. |
| `council` | `model` | any | Decides one closed question by independent votes of fresh agents. Use to let a council, a panel or several agents vote on a choice. |
| `create-verification-skill` | `model` | any | Writes a project-local verify-APP skill with launch, doctor, drive, evidence and cleanup steps and a feature map, proven once end to end. Use when a repository has no scripted proof of its UI, CLI or service behavior, or a race or retry needs a model check. |
| `decompose-plan` | `model` | any | Splits an epic or feature into child tasks a build can check: EARS criteria, scope, dependencies and a demonstration command. Use to split work into tasks, or when the plan gate refuses a child. |
| `falsify-first` | `model` | any | Tries to break a claim, root cause, coverage claim or number. Use before one enters a plan, design, gate or report, or after two fixes on it failed. |
| `find-skills` | `model` | any | Searches the catalog, then skills.sh, for a community skill out there and installs it after approval. Use when asking: is there a skill for this? |
| `harness-client` | `model` | any | Attaches to running lanes: shows what the factory does and records answers to its decisions. Use while lanes run or a lane waits on a human judgment. |
| `harness-loop` | `model` | any | Drives tracked development through the basicly loop. Use to intake, decompose, start, resume or advance an explicitly loop-managed issue through its next phase, checkpoint or gate. |
| `hill-climb` | `model` | any | Improves a plan, design, code or skill in rounds graded by fresh reviewers until a script says stop, or code against one metric with keep-or-revert attempts. Use when asked to hill-climb, iterate to a better version or improve something in rounds. |
| `interface-facts` | `model` | any | Establishes a third-party CLI flag, API field, model, price or limit from the tool and live vendor docs. Use before code depends on it. |
| `maintain-verification-skill` | `model` | any | Audits a project-local verify skill and its feature map against the current app: one read-only source reader per feature, one live session that drives every feature, and one batch of proven corrections at most. Use to audit, refresh or maintain the verify skill after the app changed, or a TLA+ model or proof after a refactor. |
| `no-comments` | `model` | any | Keeps prose comments and docstrings out of code. Use when writing a comment or docstring, or when the no-comments gate refuses a commit. |
| `node` | `model` | `node` | Runs Node and npm for the markdownlint hook and other tools. Use when npm or npx fails or resolves the wrong node binary, often on WSL. |
| `north-star` | `model` | any | Keeps one standing goal in a record and derives the backlog from it. Use to set or check a north star, or to find ready work that serves no goal. |
| `orchestration` | `model` | any | Checklists for the orchestrator session: a design proposal, a relayed decision or approval, a rehearsal order and a question to a session. Use when the orchestrator proposes, decides, relays or orders. |
| `plain-english` | `model` | any | Writes plain prose: READMEs, docs pages, design docs, release notes. Use when writing or editing text for a reader, or to remove signs of AI writing. |
| `python` | `model` | `python` | Writes typed Python with pathlib and Windows-safe subprocesses, and judges if an abstraction earns its keep. Use for .py edits, pyright types for swapped strings, an except clause, a size gate or a silenced warning. |
| `release-process` | `model` | any | Cuts a release with basicly release, pushes it and confirms it published. Use when cutting, tagging or checking a release. |
| `repair-in-place` | `model` | any | Fixes a named defect in the lane's own worktree from its findings, with no new plan. Use at REPAIR after verify or validate failed. |
| `retention-probe` | `model` | any | Tests suspected loss of repository instructions. Use when a rule seems missing, including after compaction or in a new subagent. |
| `root-cause` | `model` | any | Finds the cause of a failure, a flaky test or a bug that came back. Use when asked why something broke or keeps breaking, or before a null check. |
| `session-finish` | `model` | any | Summarizes what changed and what is still open. Use to wrap up a session, run a retro or turn its lessons into skill edits. |
| `skill-creator` | `model` | any | Writes or improves a skill with evals, a benchmark, graded versions and description tuning. Use when adding a new skill to the catalog, turning a workflow into a skill, comparing runs with and without a skill, or when a skill never gets picked up. |
| `swarm` | `model` | any | Runs a swarm of reviewers. Use for a multi-agent review, to tear down a diff or a design doc, fix everything wrong, or as adversaries to interrogate. |
| `test-discipline` | `model` | any | Rules for tests: assert what the caller sees. Use to write, fix or judge a test, before a bug fix, or to restructure code and keep what it does. |
| `tier-injection` | `model` | any | Chooses the model for an owner, a delegated agent, an advisor or an orchestrator, and installs the tier kit that pins it. Use for specialist dispatch, when deciding which model or tier a task or subagent gets, or when a subagent ignores its tier. |
| `validate-as-consumer` | `model` | any | Tries a change the way a consumer does. Use at VALIDATE, before a README claim, for a PASS verdict from before a rebase, or to show it looks the same. |
| `work-tracker` | `model` | any | Files, claims and closes records in the work tracker and notes each decision. Use to plan work, see what is ready, file a bug or claim an issue. |
| `worktree-isolation` | `model` | any | Isolates work in a sibling git worktree, then merges and cleans up. Use to keep a change out of the main checkout or when parallel tracks collide. |
| `wsl` | `model` | `wsl` | Operates WSL: wsl.exe, interop, PATH, slow /mnt/c. Use when crossing Windows and Linux, or when a tool works in a terminal but not from a script. |

<!-- docs-claims:end catalog-skills -->
