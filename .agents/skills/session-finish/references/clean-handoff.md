# Clean handoff

## 3. Clean handoff

1. Run `git status`. Remove partial edits, debug output and stray files. Name in the summary anything that you leave on purpose.
2. Check the state of records whose implementation changed. Close completed claimed work, or record its true state. Do not repeat gates or reopen closed work for a handover.
3. List task-owned background processes; stop temporary ones and identify user-requested services left running.
4. Before you restore a file from a backup, compare the backup with `git show HEAD:<path>`.
5. If new recovery facts remain, write one concise handover note on the existing root record. Mark it `[new facts]` so later notes do not replace it in the current view. Keep closed work explicitly closed; preserve facts needed after interruption and link full evidence rather than pasting it:

   ```sh
   basicly tracker write -- comments add <root-id> "[session handover $(date +%F)] [new facts] STATE: ... NEXT: ..."
   ```

6. Give back each open record that the note hands over. The holder releases it with a plain unassign, never with `--take`, so the next session can claim it without a take-over:

   ```sh
   python3 .basicly/core/kit/tracker/cli.py unassign .basicly/ledger <root-id>
   ```

7. Run `basicly cleanup --dry-run`, then `basicly cleanup --end --record <root-id>`. It removes only this session's own merged worktrees, branches and scratch folders, and names the failed condition for each artifact it keeps. `--end` refuses while this session still holds an open record that carries its handover note, and names the unassign command.
8. End with changed outcomes, actual checks and open work. Include usage figures only when available and useful. Reuse an existing equivalent handoff; no extra report commit is needed solely because a phase changed.
