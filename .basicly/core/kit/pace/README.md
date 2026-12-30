# Pace kit

**A limit must not stop the work before it is saved. This kit shows how fast each usage window
fills and gives one advice: `start`, `steady`, `fewer`, `hold` or `finish`.** The kit needs no basicly: only the
Python 3.14 standard library, no network, no subprocess and no credential file.

```console
$ python3 .basicly/kit/pace/cli.py
claude
  5-hour: 50.0% used, burn 12.4%/h (last 30 min), 74.9% at the reset 13:08 UTC (in 2h00m), read 1m ago
  weekly: 30.0% used, burn 0.4%/h (window average), 70.0% at the reset 2026-12-20 11:08 UTC (in 4d00h), read 1m ago
  advice: start: one more session or helper fits (decided by the 5-hour window)
codex
  weekly: 70.0% used, burn 0.6%/h (window average), 98.0% at the reset 2026-12-18 11:08 UTC (in 2d00h), read 10m ago
  advice: hold: complete the running task, start nothing new (decided by the weekly window)
```

The numbers in this example are invented.

| File | What it does |
| --- | --- |
| `cli.py` | the `show`, `resume`, `settings`, `hook` and `record` commands |
| `pace_base.py` | the hosts and the check of the Python version |
| `pace_windows.py` | one usage window, its name, and the merge of readings of the same window |
| `pace_state.py` | reads and writes the usage files in the state folder |
| `pace_codex.py` | reads the usage numbers from the Codex session files |
| `pace_plan.py` | the burn, the projection and the advice |
| `pace_resume.py` | the time of the next reset, the text for one resume, and the wait |
| `pace_text.py` | the text and the JSON output |
| `pace_hook.py` | one line for the agent when the advice changes |
| `pace_setup.py` | `init`, `uninstall` and `status` for a host |
| `pace_hosts.py` | the entries in the settings file of each host |
| `pace_json.py` | reads and writes a JSON file in its own style |
| `pin.py` | the version of the release that this kit came with |
| `pace_settings.py` | the thresholds and the age limits |
| `pace_config.py` | finds and reads the settings file |
| `advice_cases.json` | readings with the advice that they must give; only a copy in a repository holds it |
| `GUIDANCE.md` | the kit skill `usage-pace`, which `init` writes into each agent skill root |
| `INSTRUCTION.md` | the always-on block that `--with-instructions` writes |

## Install for a host

**One command sets up Claude Code or Codex for this user, in every repository:**

```sh
uv tool install 'git+https://github.com/niksavis/basicly@v0.81.11#subdirectory=packages/basicly-pace'
basicly-pace init --host claude
basicly-pace init --host codex
```

`init --host` first shows each change and then asks. Without a terminal it writes nothing, until
you add `--yes`. It writes these things:

| What | Claude Code | Codex |
| --- | --- | --- |
| The hook at `UserPromptSubmit` and `PostToolUse` | `~/.claude/settings.json` | `~/.codex/hooks.json` |
| The status line that records the usage | `~/.claude/settings.json` | not necessary |
| The skill `usage-pace` | `~/.claude/skills` | `~/.agents/skills` |
| The kit and a note of what it wrote | `~/.local/share/basicly/pace` | the same folder |

`CLAUDE_CONFIG_DIR`, `CODEX_HOME` and `XDG_DATA_HOME` move these places.

- **Your status line stays.** The new command gives your command the same input and prints only its
  output. Without a status line, you get a short one: `pace: start | 5-hour 40% | weekly 23%`.
- **Each other key of the settings file stays.** A file that is not valid JSON, has a key twice, or
  is not writable is refused and not changed. A linked file stays a link.
- **Codex skips a new hook until you trust it.** Start `codex`, run `/hooks` and trust both.
- **A status line in the settings of a project replaces yours there.** Claude Code then records
  nothing in that project.

`uninstall --host claude` removes exactly that. The settings file is then byte for byte the same as
before. When somebody changed the file after `init`, that change stays, and only the layout of the
file can differ. When a command that you changed or added still calls the kit, `uninstall` changes
nothing and says so. The usage readings stay, and the output names their folder. Run `init --host` again after an update of the command.
`status --host claude` compares the copy with the command that you run. It uses no network, so
install the newest `basicly-pace` first.

On Windows the status line needs Git Bash, as Claude Code does for a shell command. The Windows
commands are not tested on a real Windows host.

## Install into a repository

```sh
uvx --from git+https://github.com/niksavis/basicly@v0.81.11#subdirectory=packages/basicly-pace basicly-pace init
```

`init` without `--host` copies the kit into `.basicly/kit/pace` and writes the skill into
`.claude/skills/pace/` and `.agents/skills/pace/`. `update`, `status` and `uninstall` work as
in the other kits. Without `init`, `basicly-pace` runs from `uvx` with the same commands.

## Commands

| Command | Behaviour |
| --- | --- |
| `show` (the default) | Prints each window and one advice per host, for every host that has a source. Exit 0, also when all is unknown |
| `show --host claude` | Prints only this host. `codex` is the other value |
| `show --json` | Prints the schema `basicly.pace.v1` |
| `hook --host claude` | Reads the hook JSON of the host on stdin and prints one line for the agent when the advice changes. `codex` is the other value |
| `resume --host claude` | Prints the next reset and how this agent goes on after it. `--json` prints the schema `basicly.pace.resume.v1` with the time and a cron line in local time |
| `resume --host claude --wait EPOCH` | Waits until 10 seconds after this reset, then exits. Exit 0: go on. Exit 3: a window is still at its limit. Without EPOCH it takes the reset of the running window |
| `init --host claude` | Shows what it writes for this user, then writes it. `--yes` writes without a question. Exit 3 when nothing was written. `codex` is the other value |
| `uninstall --host claude` | Removes exactly what `init --host` wrote |
| `status --host claude` | Exit 0 when the copy of this user is the same as this command, else 1 with both versions and the command that repairs it |
| `settings` | Prints each setting in use and the path of the settings file, as TOML |
| `record --host claude` | Reads the status line JSON of Claude Code on stdin, saves the numbers and prints nothing. `--line` then prints one short status line. Exit 1 and one line on stderr when stdin is not JSON or the folder is not writable |

`show` writes nothing. With a Python older than 3.14 each command ends with exit 1 and one line that
names the command that works.

## The hook

**`hook` tells the agent about a new advice, so that it does not have to ask.** It is made for the
hook events `UserPromptSubmit` and `PostToolUse` of Claude Code and Codex. It prints a line in these cases:

- The advice is not the one that this session heard last. A first `start` prints nothing.
- The advice is `hold` as before, but now the weekly window decides it, or no longer decides it.
  The two give different work.
- Fewer sessions fit than this session heard last. A larger number prints nothing.
- A window longer than one day reaches `weekly_guard`. This comes once for each such window.

```text
Usage pace of claude: hold (before: start): go on with small tasks, start nothing beside them: 1 of 3 sessions fits, the others end their item and rest (5-hour: 91.0% used, 107.5% at the reset, resets 13:10 UTC (in 1h02m))
```

A third line asks for one resume, see "Go on after the reset".

Else it prints nothing. An `unknown` advice is no change, and the last known advice stays. The exit
code is 0, or 1 for a wrong command, and never 2. So the hook never blocks the work. A wrong
settings file gives one line on stderr.

- **Each session hears each change.** The last advice of a session is a small file in the folder
  `sessions` of the state folder. The file name is a hash of the session id. Files that did not
  change for 8 days go away.
- **Between tools it looks at most once in 60 seconds.** A new prompt always looks.
- **Calls at the same time give one line.** One call answers, the others print nothing.
- **Without a writable folder only a prompt gets the line**, and then each prompt gets it again.
- **A subagent hears nothing.** The main session gets the line and decides.

## Go on after the reset

**An agent that stops for the 5-hour window must plan its own resume.** At `fewer`, `hold` or `finish` the
hook line asks for it once per window, with the exact time and command. Without a hook,
`resume --host claude` prints the same.

| Agent | How it goes on |
| --- | --- |
| Claude Code | One `CronCreate` job in the open session, at the minute of the reset. For a reset at minute 00 or 30 it is one minute later, because Claude Code runs such a job up to 90 seconds early. The job first runs `resume --wait` |
| Codex | It runs `resume --wait` and goes on when that ends. The command line of Codex has no scheduler (checked 2026-12-16 with 0.178.0) |
| Copilot | No usage source, so no advice. A person can type `/after` in an open session |

`--wait` reads the usage again after the reset. When the old window still shows because its reset
moved, it reads again every 5 seconds for at most 5 minutes.

**Not covered:**

- A closed session. The job of Claude Code lives in the session, and a wait ends with its agent.
- The hour in which the clocks go back. The job can then run one hour early and wait.
- A machine that sleeps at the reset. The wait goes on when the machine is awake again.
- A stop for a weekly window. The kit then gives no resume.
- Work that the agent did not save. The kit cannot see if work is left, so the agent decides.

## Where the numbers come from

| Host | Source |
| --- | --- |
| Claude Code | The status line input, `rate_limits.five_hour` and `rate_limits.seven_day`. Something must record it, see below |
| Codex | The session files `$CODEX_HOME/sessions/YYYY/MM/DD/rollout-*.jsonl`, or `~/.codex/sessions` without `CODEX_HOME`. Nothing to set up |
| Copilot | No source found, checked 2026-12-16 |

**Claude Code gives these numbers to the status line and not to hooks.** The
`rate_limit_event` of `claude -p` is not used, because no vendor page names it.

**From Codex the kit uses three numbers and the time**: `used_percent`, `window_minutes` and
`resets_at` of each limit. It does not use or print the plan, the limit name or the credits. It
reads the newest 20 files of the newest 31 day folders, at most the last 4 MiB of each file and
32 MiB in total. It does not read compressed session files (`.jsonl.zst`). When the newest event
carries no numbers, the kit uses the newest event that does.

**The kit never merges two hosts.** Each host has its own account. The kit cannot see a change
of account on the same host. The old account's reading can hold the advice back until its window
resets or the new account reports that window.

**The percent of a window does not fall before its reset.** An idle Claude Code session can still
show an older, lower number, so the kit ignores a lower one. When the host really lowers the
percent, the window is `unknown` until the percent is back or the window resets. Codex writes only
after an answer, so a lower Codex percent counts 10 minutes after the last higher one.

## Record from Claude Code

`init --host claude` does this step, see "Install for a host". When `orch-statusline-tap` or
another writer of the same format already records the numbers, the second writer does no harm.

To do it by hand, call `record` from your status line. This script keeps an existing status line:
it gives the same input to both commands and prints only the output of yours.

```sh
#!/bin/sh
input=$(cat)
printf '%s' "$input" | basicly-pace record --host claude 2>/dev/null
printf '%s' "$input" | bash "$HOME/.claude/statusline.sh"
```

`record` took 37 to 54 ms in 20 runs of `cli.py` with a small input (measured 2026-12-16 on WSL).
Claude Code sends `rate_limits` only after the first answer of
a session, and only for a subscription account. Without it, `record` writes nothing and exits 0.

## Windows

**The data decides which windows exist.** No 5-hour window is assumed: an account with only a
weekly window gets its advice from the weekly window. The name of a window comes from its
length, for example `5-hour`, `weekly` or `90-minute`. A window without a length is the `window of
unknown length`.

## Burn and projection

| Window | Burn |
| --- | --- |
| at most one day long | the rise over the last 30 minutes, when readings span at least 15 minutes; else the window average. The percent at the start of the 30 minutes comes from the readings before and after it |
| longer than one day | the window average |

The window average is the used percent divided by the time since the window started. It is
unknown while the window is younger than a tenth of its length, or a seventh for a long window:
30 minutes of a 5-hour window, 24 hours of a weekly window. The projection at the reset is the
used percent plus the burn times the hours to the reset.

**The average of a weekly window counts nights and breaks.** Early in the week it can be too high
or too low. For this reason a longer window says `finish` only from its used percent.

**The goal is `target` percent at the reset.** Work that is too slow leaves percent unused. Work
that is too fast ends at the limit before the reset, and the sessions then wait.

## Turns that keep the cache warm

**A session that rests for more than an hour starts cold, and that costs percent.** On a Claude
subscription the prompt cache ends 60 minutes after the last turn. To write it again costs about 20
times as much as one short turn that reads it. When the reset is more than 55 minutes away, the hook
line and `resume --host claude` name a time for a short turn every 50 minutes. `keep_warm` in the
JSON holds the same times. From 19 turns on none is named, because a cold start then costs less.

The kit cannot see how long the cache of a session lives. With a cache of 5 minutes, for example on
extra usage, these turns do not help: plan none. Codex gets no such time.

## The rule for the advice

| Advice | A window of at most one day | A longer window |
| --- | --- | --- |
| `finish` | the used percent is at or above `wrap_up`, or the window reaches `target` before its reset and within `save_s` | the used percent is at or above `weekly_stop` |
| `hold` | the used percent is at or above `hold` | the used percent or the projection is at or above `hold` |
| `fewer` | the projection is more than 5 percent above `target` | never |
| `steady` | the projection is at most 5 percent below or above `target` | never |
| `start` | else, also without a projection | else |

The first row that is true decides.

**`fewer` never means that all stop.** The line says how many sessions fit: the sessions at work
times the allowed burn divided by the burn, rounded down and at least 1. The allowed burn is the
percent left up to `target` divided by the hours to the reset. A session that works alone goes on
without helpers. A `hold` with the same projection names this number too.

A session is at work when the hook checked it in the last 15 minutes. The count does not see
helpers, other machines and sessions without the hook. Without a count, the line has no number.
Each session reads the same line, so a person or one leading agent says who goes on.

The time to `target` comes from the burn of the last `save_s` seconds, so it ends soon after all
workers stop. When the readings of that time span less than a third of it, the burn of the table
above takes its place. When the projection of a longer window is unknown, its used percent alone
decides and the line says so.

`finish` means: save the work first, then go on in small steps while percent is left.

**`advice_cases.json` holds readings with the advice that they must give, at the default
settings.** Another program that computes the advice can test against this file. `readings` holds
pairs of a time and a used percent, and each time is in seconds since 1970. `sessions` is the number
of sessions at work and `sessions_fit` the number that fits.

The host gets one advice, the most careful one of the windows that count. The order is `start`,
`steady`, `fewer`, `hold`, `finish`. When two windows say `hold`, the longer one
decides. When it decides `hold` and the 5-hour window fills too fast, the line also says how many of
several sessions fit:

- A window of at most one day always counts.
- **The weekly guard:** a longer window counts from `weekly_guard` percent used on. Below that it
  is shown and does not change the advice.
- When no shorter window has a usable reading, the longer window always counts.
- **An old reading can make the advice more careful and never less.** When another window has a
  fresh reading, one that is past the age limit and at most one hour old still means `finish` at
  `wrap_up` or `weekly_stop`, and `hold` for a longer window at `weekly_guard`.
- **`start` needs a fresh reading of each window that counts.** Without one, `start` becomes
  `unknown` until the next reading or the reset of that window.

## Settings

One TOML file sets the values for this user. The limits belong to the account and not to a
repository, so there is no file per repository. The kit reads the first place that applies:

1. the file that `BASICLY_PACE_CONFIG` names. It must exist.
2. `$XDG_CONFIG_HOME/basicly/pace.toml`, or `~/.config/basicly/pace.toml` without it; on Windows
   `%APPDATA%\basicly\pace.toml`. Without a file, the defaults apply.

Write only the values that you change, for example:

```toml
weekly_stop = 98
save_s = 1200
```

`basicly-pace settings` prints each value in use and the path of the file. **A wrong file gives no
advice:** `show` and `settings` end with exit 2 and name the key, its value and the allowed range.
`record` does not read the file.

Three pairs have an order: `hold` and `weekly_guard` must not be above `target`, and `weekly_guard`
must not be above `weekly_stop`. **`target` also caps `wrap_up` and `weekly_stop`:** with a `target`
of 80, `finish` comes at 80 percent.

| Setting | Default | Meaning |
| --- | --- | --- |
| `target` | 100 | the percent that the window can reach at the reset |
| `hold` | 90 | the percent from which no more work starts: the used percent, for a longer window also the projection |
| `wrap_up` | 95 | the used percent of a window of at most one day that means `finish` |
| `weekly_guard` | 50 | the used percent from which a longer window counts |
| `weekly_stop` | 95 | the used percent of a longer window that means `finish` |
| `save_s` | 900 | the seconds that an agent needs to save its work before the limit. 15 minutes are an assumption, not a measurement |
| `max_age_s` | 600 | the age in seconds after which a reading of Claude Code is unknown |
| `codex_max_age_s` | 21600 | the same for Codex |

**Codex has a limit of 6 hours because it writes a reading only while it works.** When Codex does
not run on this machine, only another machine can raise the percent, so an older reading is still
useful. 6 hours is about 4% of a weekly window. The limit is an assumption, not a measurement.

## Unknown

The kit prints `unknown`, the reason and the fix in one line. It never prints a number that no
host gave. The JSON has the same states in `state` and `reason`:

| `reason` | Meaning |
| --- | --- |
| `no-source` | the host has no reading on this machine |
| `old-reading` | the last reading is past the age limit |
| `past-reset` | the window reset and has no newer reading |
| `clock` | the reading is from the future |
| `no-reset-time` | the percent is known and the projection is not. A reset time later than the window is long counts as missing |
| `too-young` | the percent is known and the burn is not |

A percent over 100 is shown as 100. A window that reset more than a day before the newest
reading of its host is not shown, because the host no longer reports it.

## The state folder

`BASICLY_USAGE_SNAPSHOT_DIR` when set; else `$XDG_STATE_HOME/basicly/usage-snapshots`, or
`~/.local/state` without it; on Windows `%LOCALAPPDATA%\basicly\usage-snapshots`. The kit reads
the file of each writer. `record` writes only `pace-claude.json`, and `hook` only the folder
`sessions`. The format is
`basicly.usage-snapshot` version 1, which `orch pace` also reads. Two fields are optional:

- `host`: `claude` or `codex`. Without it the host is `claude`.
- `other_windows`: a list of window objects with `minutes`, for each window that is not the
  5-hour or the weekly window of Claude Code.

**A writer for another host must put every window into `other_windows`**, also a weekly one. A
reader that does not know `host` takes `windows` as Claude Code numbers and would mix two
accounts. The name `pace-codex` is reserved and has no writer yet.

## Failure mode

**`show` fails open.** A file that it cannot read counts as no reading, and the output says
`unknown`. `record` never changes the status line: its stdout is always empty.
