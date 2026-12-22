---
name: usage-pace
description: Read the pace of each usage window and one advice - start, hold or finish - before the limit stops the work. Use when another task or agent may start, before a long task, when the user asks how much usage is left, or when a limit may stop the work before it is saved.
---

# Usage pace

**One command tells if more work fits into the usage window.** It reads numbers that the host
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
| `start` | More work fits. Take the next task. |
| `hold` | Complete the work that runs. Start no other task or agent until the command says `start` again. |
| `finish` | Save the work now: commit it, or write down its state and the next step. Then stop. Do not start the next task, also when it is small. |
| `unknown` | No window has a usable reading. Use the fix that the line names. Do not guess a number. |

## Go on after the reset

**Nothing starts the held work again, except you.** At `hold` or `finish`, when work is left:

1. Save its state: what is done, and the next step.
2. Run `resume --host` with your own host and do what its line says. In Claude Code that is one
   `CronCreate` job at the reset. In another agent it is the command `resume --wait`, which ends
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
  window.

The kit README, in the folder of `cli.py`, tells how to record the numbers of Claude Code.
