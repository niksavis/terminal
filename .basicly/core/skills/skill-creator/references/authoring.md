# Authoring the source

How to write the body, the references and the scripts of a catalog skill. The `catalog-authoring` skill owns the source format. This page adds what a skill needs.

## The body

- Open with one or two sentences that say what the skill does and what "done" means.
- Put the rules that the agent must follow on every path in the body, as short commands. A rule that only one path needs goes into a reference.
- Write the steps in order, one action per step. Name the real command, file or flag.
- End with "Read when needed": one line per reference that says when to read it.
- Keep the body under 500 lines. `skills-check` refuses a longer body.

## References

- Put each reference in `references/`, one level deep. Link every reference from the body. `skills-check` refuses a link to a missing file or a deeper path.
- Start a reference of more than 100 lines with a `## Contents` heading in its first 20 lines.
- One topic per reference. Name the file by its topic.

## Scripts

- Put scripts in `scripts/`. A script that a consumer runs uses the Python standard library only, so that `python -B -S scripts/NAME.py --help` works with no package installed.
- A script prints a `usage:` line for `--help`, and a refusal names the wrong input and the correct command.
- A script makes no network call of its own and writes nothing outside the folder it is given, except a file the user names.
- Add tests for each script in `tests/` and run that test file only.
- Put no prose comment or docstring in a script. The no-comments hook refuses them.

## Build and check

```sh
uv run basicly skills-build && uv run basicly build
uv run basicly catalog lint
uv run basicly skills-check
```

`catalog lint` reports the measured `token_cost.listing` of the description. Write the number it asks for into `skill.yaml`.

Read the projected `.claude/skills/<name>/SKILL.md` back once after the build. Check that every link resolves and that the body says what the source says.
