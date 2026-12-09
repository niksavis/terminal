# Find items

> This is an invented example. Pantry is a made-up kitchen stock app, and `pantry-drive` is its made-up test driver.

A user filters the stock by name or by note text, opens a hit, and can tell "no item matches" apart from "the filter is broken".

## Sub-features

- `find-open`: each page entry point shows the filter box.
- `find-hit`: a filter returns items whose name or note matches, and changes no data.
- `find-open-hit`: a hit opens the detail view of that item.
- `find-none`: a filter with no hits shows a full "nothing found" state.
- `find-reset`: clearing the filter brings back the normal list.
- `find-cli`: the terminal returns the same hits.

## How to get to it (user POV)

- The `Find` button in the top bar of the page.
- The `f` key, when no text field on the page has focus.
- The command `pantry find <text>` in a terminal.

## Driving it with pantry-drive

Preconditions:

- Pantry answers on `http://127.0.0.1:5310`.
- The throwaway data folder holds `Rolled oats` with the note `breakfast`.
- `pantry-drive check` prints the expected address and data folder.

- **Button.** Press `Find`. Run `pantry-drive web click --role button --name "Find"`. A panel named `Find items` opens, and its search field has focus.
- **Shortcut.** Close the panel, click the page background and press `f`. Run `pantry-drive web press --key "f"`. The same panel opens, and no letter appears on the page.
- **Name hit.** Type `oats`. Run `pantry-drive web fill --role searchbox --name "Find items" --value "oats"`. The `Hits` list shows `Rolled oats` and does not show `Olive oil`.
- **Note hit.** Change the text to `breakfast`. Run `pantry-drive web fill --role searchbox --name "Find items" --value "breakfast"`. `Rolled oats` is still listed, with the matching part of its note.
- **Open a hit.** Press `Rolled oats`. Run `pantry-drive web click --role link --name "Rolled oats"`. The panel closes, and the detail view is titled `Rolled oats`.
- **No hits.** Open the panel again and type `saffron`. Run `pantry-drive web fill --role searchbox --name "Find items" --value "saffron"`. Once the filter has run, a status reads `Nothing found`.
- **Reset.** Press `Clear`. Run `pantry-drive web click --role button --name "Clear"`. The search field is empty, and the `All items` list is back in place of the hits.
- **Terminal hit.** Run `pantry-drive sh -- pantry find "oats" --json`. The exit code is `0`, and the output is a list with one item, named `Rolled oats`.
- **Terminal miss.** Run `pantry-drive sh -- pantry find "saffron" --json`. The exit code is `0`, and the output is `[]`.
- **Proof.** Keep the panel open with the `oats` hits. Run `pantry-drive web snapshot --a11y --out artifacts/find/hits.a11y.txt` and `pantry-drive web screenshot --out artifacts/find/hits.png`. Both files show Pantry, the filter text and `Rolled oats`.

## Gotchas

- With focus in the item form or the search field, the `f` key types a letter and opens nothing.
- The hits refresh a moment after the last key press. Wait for the hits list or the `Nothing found` status, never for a fixed time.
- Items marked used up are hidden unless `Show used up` is on.
- The terminal prints a table unless you pass `--json`. Use `--json` for checks that must not drift.
- Opening a hit changes the page. Open the panel again before you check the next filter.
