# Regression test first

> Adapted by basicly on 2026-12-08 from cursor/plugins pstack at fed69df5f88e94d4915417e88d6f7c37759625b6 (MIT, Copyright (c) 2026 Lauren Tan, see `../LICENSE.txt`). Source: `pstack/skills/tdd`.

Use this when you fix a bug that has a clear and cheap test path, or when someone asks for a failing test or a regression test. Make the bug run as a test before you change the code. The goal is one focused test that fails before the fix and passes after it.

## Steps

1. **Understand the bug.** Name the intended behaviour, the current behaviour, the code path, and the smallest input that shows the bug.
2. **Choose the narrowest check that already exists.** Extend the unit, component, integration or regression test that already covers that code path. Do not build a new harness only to follow these steps.
3. **Write the failing test first.** It states the intended behaviour, not the current code.
4. **Run it before the fix.** It must fail for the reason you expect. When it passes, or fails for another reason, correct the test first.
5. **Fix the bug** with the smallest change that keeps the nearby contracts.
6. **Run it again.** It must pass.

## When a failing test is too expensive

Some tests need a broad harness, brittle mocks, a slow end-to-end setup, production-only state, unclear steps to reproduce, or many unrelated fixtures. For such a bug, use the closest check that runs instead: a short script, a command that reproduces the bug, a browser run, a snapshot comparison, a log assertion or a focused integration check.

No new test is better than a bad test. A bad test mostly tests mocks, copies the current code, depends on timing or global state, needs expensive infrastructure for a small fix, or would be deleted right after it proved the fix.

## Guardrails

- Do not change a test so that it matches wrong code.
- Do not weaken an assertion unless the expected behaviour really changed, and say why.
- Keep the test on the bug. Do not add unrelated fixtures or coverage.
- For a flaky bug, make the test deterministic and name the signal that it pins.
- When the bug shows a class of failures, land the focused test first, then add the sibling cases.

## Report

- Name the test or check that failed before the fix, and its failure.
- Name the run that passed after the fix, and any other check you ran.
- When you could not show a failure before the fix, say why and name the closest check you used.
