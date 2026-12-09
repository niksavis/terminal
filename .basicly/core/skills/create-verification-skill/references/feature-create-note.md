# Add an item

> This is an invented example. Pantry is a made-up kitchen stock app, and `pantry-drive` is its made-up test driver.

A user adds an item with a name and a quantity, from the page or from a terminal. A half-filled form can be abandoned, and the saved item can be read back from a second view.

## Sub-features

- `add-open`: each page entry point shows an empty item form.
- `add-save`: the name and the quantity are stored.
- `add-abandon`: a half-filled form is thrown away and nothing is stored.
- `add-cli`: the terminal stores an item with the same fields.

## How to get to it (user POV)

- The `Add item` button in the top bar of the page.
- The `a` key, when no text field on the page has focus.
- The command `pantry add --name <name> --qty <number>` in a terminal.

## Driving it with pantry-drive

Preconditions:

- Pantry answers on `http://127.0.0.1:5310`.
- There is no item named `Basmati rice`.
- `pantry-drive check` prints the expected address and the throwaway data folder.

- **Show the form.** Press `Add item`. Run `pantry-drive web click --role button --name "Add item"`. A form named `New item` opens, and the `Name` field has focus.
- **Fill it in.** Enter a name and a quantity. Run `pantry-drive web fill --role textbox --name "Name" --value "Basmati rice"` and `pantry-drive web fill --role spinbutton --name "Quantity" --value "3"`. The `Save item` button turns active.
- **Store it.** Press `Save item`. Run `pantry-drive web click --role button --name "Save item"`. A status reading `Item added` shows, and the item row reads `Basmati rice: 3`.
- **Read it back.** Go to the full list and open the item again. Run `pantry-drive web click --role link --name "All items"` and `pantry-drive web click --role link --name "Basmati rice"`. The detail view shows the name and the quantity 3.
- **Abandon a form.** Open a new form, type `Throwaway` as the name and press `Discard`. Run `pantry-drive web click --role button --name "Add item"`, `pantry-drive web fill --role textbox --name "Name" --value "Throwaway"` and `pantry-drive web click --role button --name "Discard"`. The list comes back, and it has no `Throwaway` row.
- **Add from the terminal.** Run `pantry-drive sh -- pantry add --name "Sea salt" --qty 1 --json`. The exit code is `0`, and the output holds the id and the name of the new item.
- **Proof.** Show the full list with both new items. Run `pantry-drive web snapshot --a11y --out artifacts/add-item/list.a11y.txt` and `pantry-drive web screenshot --out artifacts/add-item/list.png`. Both files show `Basmati rice` and `Sea salt`.

## Gotchas

- With focus in a text field, the `a` key types a letter and opens no form.
- Pantry trims spaces from names when it stores them. Check the name as the list shows it, not the text you typed.
- The `Item added` status by itself proves nothing. Open the item again from the list.
- Cleanup deletes `Basmati rice` and `Sea salt`, and keeps their proof files.
