# Pantry verification map

> This is an invented example. Pantry is a made-up kitchen stock app, and `pantry-drive` is its made-up test driver.

This folder holds the verification recipes for what a Pantry user can see and do. An agent reads this index first and then follows the feature file for the behavior it must check.

## Starting state

- Start Pantry on `http://127.0.0.1:5310`, with a data folder that the run creates and throws away.
- Point `PANTRY_HOME` at a fresh folder for each run, for example `"$RUN_DIR/pantry"`. Two runs at the same time then never touch the same data.
- Load two items before any recipe: `Rolled oats` (2 packs) and `Olive oil` (1 bottle).
- Make sure that `pantry-drive` and the `pantry` command are on `PATH`.
- Run `pantry-drive check`. Go on only when it prints the expected address, data folder and build id.
- Drive only a Pantry process that this run started itself.

## How to drive

- Each recipe begins in the starting state, except where its own preconditions say something else.
- Find page elements by role and accessible name. Do not use CSS classes or the position of an element in the page.
- Copy every command exactly, with its quotes and flags.
- Send browser steps through `pantry-drive web`, and terminal steps through `pantry-drive sh -- <command>`.
- After a step that changes data, put the loaded items back. Keep every proof file when you clean up.

## What counts as proof

- Record the action and the state it led to, not only the last screen.
- For a page, save an accessibility snapshot and a screenshot in which the Pantry name is visible.
- For a terminal step, save the command, its standard output, its error output and its exit code.
- For a change to stored data, read the value back through a second view that does not write.
- Tag each proof file with the feature id and the entry point that produced it.
- When a path cannot be reached, report the command you tried and the precondition that was missing.
- Never mark an entry point as checked because a different entry point worked.

## Shape of a feature file

A feature file opens with an H1 title and a short paragraph on what the user sees. Then come four H2 sections, always in this order:

1. `Sub-features`: one short id per behavior, with a line that describes it.
2. `How to get to it (user POV)`: the full list of ways a user reaches the feature.
3. `Driving it with <harness>`: a `Preconditions:` list first, then one labeled bullet per step, each with the user action, the exact command and the result to observe.
4. `Gotchas`: the traps that waste a run or make its proof worthless.

Leave the internals of the app out of this map. Write down only what a user touches: paths, handles that do not change, the state each recipe needs, the commands, and the proof that can be seen.

## Features

- [Add an item](feature-create-note.md): adding stock from the page and from the terminal, giving up a half-filled form, and reading the saved item back.
- [Find items](feature-search.md): the filter box, its keyboard shortcut and the terminal filter, with hits, no hits and a cleared filter.
