# gitleaks

Find passwords, tokens and keys in git changes, in git history and in files. Use it before a commit or before you share a file.

## Rules

- **Add `--redact` to every command.** Without it, every report shows the secret, and the secret then goes into your log and your context.
- **Never add `-v`, also not with `--redact`.** It prints the whole line and hides only one finding of it, so a second secret on the same line stays readable.
- **Print only the file, the line and the rule of a finding.** The last two commands below do that.
- **Use `--staged` before a commit.** `--pre-commit` alone reads only changes that are not staged, so it passes with a staged secret.
- **Add new files to git first.** `--staged` does not see an untracked file. `gitleaks dir` does.
- **`gitleaks git` without `--staged` reads commits only.** It passes with a secret that is staged and not committed.
- **Tell the person to revoke a pushed secret.** A secret in a pushed commit is known to others, and a deleted line stays in the history.
- **Do not add an ignore entry to get a pass.** Ask the person when a finding looks wrong.

## Commands

```bash
gitleaks git --staged --redact --no-banner
gitleaks git --redact --no-banner
gitleaks dir . --redact --no-banner
gitleaks git --staged --redact --no-banner -f json -r - | jq -r '.[] | "\(.File):\(.StartLine) \(.RuleID)"'
gitleaks dir . --redact --no-banner -f json -r - | jq -r '.[] | "\(.File):\(.StartLine) \(.RuleID)"'
```

## Output

- Exit code 0 means no finding. Exit code 1 means findings or an error, so read the message.
- Without a report, it prints only the number of findings.
- After the pipe to `jq`, the exit code is that of `jq`. Take the verdict from a command without a pipe.
