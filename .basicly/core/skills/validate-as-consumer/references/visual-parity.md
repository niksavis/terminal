# Prove visual parity

> Adapted by basicly on 2026-12-08 from cursor/plugins pstack at fed69df5f88e94d4915417e88d6f7c37759625b6 (MIT, Copyright (c) 2026 Lauren Tan, see `../LICENSE.txt`). Source: `pstack/skills/poteto-mode/playbooks/visual-parity.md`.

Use this when a change must keep a page or a component looking exactly the same, for example a migration to another framework or a rewrite of the styles. The baseline is the specification. Image diffs decide parity, not a look by eye.

1. Build the baseline first, before any change: a harness that takes screenshots of the current component in each of its states, and of the target when two implementations must match. Without a baseline there is no parity claim.
2. Do not change the harness, do not change the baseline, and do not restructure a component to make a diff pass. If the baseline looks wrong, stop and ask.
3. Change one component at a time. Shared parts change first, as a phase that blocks the rest.
4. Compare each component with its baseline by image diff, at every viewport width the layout claims. A diff that is not zero is a failure. Find the cause of each changed pixel, and repeat until the diff is zero.
5. Report each component, its diff result, where the baseline harness is, and what is left.
