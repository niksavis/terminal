# sed

Replace text in files. Linux has GNU sed and macOS has a different sed, so some options do not work the same.

## Rules

- **Preview with `-n` and the `p` flag before you write.** It prints only the changed lines and writes nothing.
- **Give `-i` its suffix in the form that fits the system.** GNU sed takes `-i` alone. The sed of macOS needs a suffix, and `''` means no backup. `-i.bak`, with no space, works with both and keeps a backup.
- **Use `-E` for groups and `+`.** Without it, `+` and `( )` are plain text on macOS.
- **Escape `. * [ ] ^ $` and `\` in a literal pattern, and `&` and `\` in the replacement.** With `-E`, escape `+ ? ( ) { }` and `|` too. For a path, use another delimiter such as `#`.
- **Select the files first with `rg -l0` or `fd -0`.** A wide file list changes many files at once.
- **Do not trust exit code 0.** sed returns 0 also when nothing matched. Count the matches.

## Commands

```bash
sed -n 's/old/new/gp' file.ts
sed -i.bak 's/old/new/g' file.ts
sed -i 's/old/new/g' file.ts     # GNU sed
sed -i '' 's/old/new/g' file.ts  # macOS
sed -E 's/v([0-9]+)/version-\1/g' file.txt
sed 's#/old/path#/new/path#g' file.txt
```

Replace across many files in three steps. Go on only when the first count is what you expect, and not 0:

```bash
rg --count-matches --no-filename -F 'old_api' | awk '{s+=$1} END {print s+0}'
rg -l0 -F 'old_api' | xargs -0 sed -i.bak 's/old_api/new_api/g'
rg --count-matches --no-filename -F 'new_api' -g '!*.bak' | awk '{s+=$1} END {print s+0}'
```

The last count must equal the first, plus the matches of the new text that were there before. Then read `git diff` and delete only the `.bak` files that this replacement made.

## Output

- Without `-i`, sed prints the whole text to stdout and does not change the file.
- With `-i`, sed prints nothing.
- `sed --version` works only with GNU sed.
