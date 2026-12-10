# Search examples

## From a request to a search

| What the user says | The search to run |
| --- | --- |
| "our Postgres migrations keep breaking" | `npx skills find postgres migration` |
| "write better commit messages for me" | `npx skills find commit message` |
| "set up end-to-end tests for the checkout page" | `npx skills find e2e playwright` |

## How to offer a result

This is a made-up skill. Show a real result in the same shape: what it does, who publishes it, how many installs it has, the install command and its page.

```text
"sql-migration-review" (made up) checks database migrations for locking and
rollback problems. Publisher: example-org. Installs: 12K.

Install it for this project with:
npx skills add example-org/skills@sql-migration-review

Page: https://skills.sh/example-org/skills/sql-migration-review
```

## Words that find skills

| Area | Words to try |
| --- | --- |
| Frontend | react, vue, svelte, tailwind, nextjs |
| Backend and data | postgres, sql, api, graphql, migration |
| Tests | e2e, playwright, jest, pytest, coverage |
| Shipping | docker, deploy, ci-cd, release, kubernetes |
| Writing | readme, changelog, docs, commit message |
| Review | code review, refactor, lint, security |
| Interface | accessibility, design system, ux |

- Two precise words beat one broad word. "playwright e2e" finds more useful skills than "tests".
- If a word finds nothing, try a near word, for example "release" after "deploy".
- Large collections include `vercel-labs/agent-skills` and `ComposioHQ/awesome-claude-skills`.
