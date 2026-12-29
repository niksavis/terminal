---
name: usage-pace
description: Read the pace of each usage window and one advice - start, steady, fewer, hold or finish - so that the work reaches the limit at the reset and not before it. Use when another task or agent may start, before a long task, when the user asks how much usage is left, or when a limit may stop the work before it is saved.
---

# Usage pace

**The goal is 100 percent at the reset. Percent left over is a loss, and a limit hours before the
reset is a loss too.** One command tells which way to correct. It reads numbers that the host
already wrote on this machine. It makes no network call and reads no credential file.

```sh
python3 .basicly/kit/pace/cli.py                 # each host that has a source
python3 .basicly/kit/pace/cli.py --host claude   # one host
python3 .basicly/kit/pace/cli.py --json          # the schema basicly.pace.v1
python3 .basicly/kit/pace/cli.py resume --host claude   # how to go on after the reset
```

## What to do with the advice

| Advice | Do this |
| --- | --- |
| `start` | One more session or helper fits. Take the next task. |
| `steady` | The speed is right. Go on and take the next task. Start nothing beside it. |
| `fewer` | Too many work at the same time. The line says how many sessions fit. When you work alone, go on without helpers and do not stop. Else the person or agent that gives out the work says who goes on. The others end their item and rest. |
| `hold` | Go on with small tasks. Start no session or helper beside them. When a weekly window decides, complete the running task and start nothing new. |
| `finish` | Save the work first: commit it, or write down its state and the next step. Then go on in small steps while percent is left, and save after each step. Start no session or helper. |
| `unknown` | No window has a usable reading. Use the fix that the line names. Do not guess a number. |

## Go on after the reset

**Nothing starts the held work again, except you.** When you rest with work left:

1. Save its state: what is done, and the next step.
2. Run `resume --host` with your own host and do what its line says. In Claude Code that is one
   `CronCreate` job at the reset. When the line also names times that keep the cache warm, plan them
   too: each is one short turn, and it costs less than a cold start. In another agent it is the command `resume --wait`, which ends
   after the reset.
3. After the wait, exit 0 means: go on with the saved work. With exit 3, do not go on. Do what its
   last line says.

Plan one resume per window. When the hook line already asked for it, or a job exists, plan no other.
Plan none when no work is left. Before a reset of the weekly window, `resume` gives no time.

## Rules

- **Read the advice of your own host.** Each host has its own account, so the output has one
  advice per host. An advice for `codex` says nothing about `claude`.
- **Ask again before each new task or agent.** A reading of Claude Code is usable for 10 minutes and a
  reading of Codex for 6 hours.
- **Report `unknown` as unknown.** It is not zero and it is not permission to start.
- **The percent is for the whole account.** Other sessions and other machines use the same
  window. The count of sessions covers only this machine, and only sessions with the hook.

The kit README, in the folder of `cli.py`, tells how to record the numbers of Claude Code.
