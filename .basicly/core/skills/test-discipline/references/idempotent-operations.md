# Operations that are safe to run again

A command, a lifecycle step or a processing loop runs among crashes, restarts and retries. Design each operation that changes state so that it reaches the correct state however many times it runs, and wherever the last run stopped.

- **Start from the state that exists.** Read the current state, compare it with the goal, and apply only the difference. Do not replay what the last run meant to do.
- **Make what a run leaves behind visibly stale.** A lock, a temporary file, a half-written record or a claimed job must carry evidence that the next run can read, wherever the last run stopped.
- **Write to a temporary path, then rename it into place.**

## The test

- Run the operation twice. The second run must leave the same state as the first.
- Stop the first run at each point where it can crash, then run it again. The end state must be the same.
- When the result depends on what a stopped run left behind, add a step that reconciles it, and a test for each stop point.
