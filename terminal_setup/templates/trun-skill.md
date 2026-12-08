---
name: trun
description: Runs one shell command with a clean shell, a background switch, a capped print and the full output saved to a file. Use for a build, a test run or any command whose output may be long or that may run for minutes.
---

# trun

`trun` runs one command in a new shell in the current folder: `bash -c` on Linux, WSL and macOS and in Git Bash on Windows, and pwsh 7 when you call it from pwsh or cmd on Windows. Nothing the command changes, such as the folder, a variable or an alias, stays for the next call.

## Commands

```bash
trun -d "run the tests" -a 300 "uv run pytest -q"
trun -a 0 "npm run dev"
trun -- "-command-that-starts-with-a-dash"
```

- `-d` is a short description, saved with the run.
- `-a` is `async_after`: after this many seconds the command moves to the background and keeps running. The default is 120. The value is 0 to 3600, and 0 starts it in the background at once.

## What it prints

- The first line states the result: `[trun] exit N | L lines, B bytes | saved PATH`, or `[trun] background pid N | log PATH`.
- Then at most 400 lines and 12,000 bytes from the head and the same from the tail of the merged stdout and stderr, with one marker line that names what was left out. `TRUN_LINES` and `TRUN_MAX_BYTES` change the limits.
- The full output is always saved: under `XDG_STATE_HOME/terminal/runs`, or `LOCALAPPDATA\terminal\runs` on Windows, from Git Bash too. Read it with `tail`, `rg` or `Get-Content` instead of running the command again.
- The last line is `exit N` or `background pid N log PATH`.

## Background runs

- Read the log: `tail -n 50 PATH`, or `Get-Content -Tail 50 PATH` on Windows.
- Stop it and every program it started: `kill -- -N` on Linux, WSL and macOS, `taskkill /T /F /PID N` on Windows. `Stop-Process -Id N` stops only the pwsh that runs the command.

## Inside Claude Code

- Set the Bash tool timeout above `async_after`, and keep `async_after` at most 590. When the Bash tool times out first, it moves trun itself to its own background task and the pid line never reaches you.
- The Bash tool keeps the working folder between calls inside the project, but trun never does: every trun call starts in the folder you call it from. Pass the folder in the command, such as `trun "cd sub && make"`.
- The Bash tool shows only a 2 KB head of an output over about 30,000 characters. trun keeps its whole print under that limit, so the first and last lines always arrive.
