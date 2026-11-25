# Conventional Commits — type cheat sheet

Pick the type that describes the **dominant** change in the diff. If two
types fit equally well, that's usually a sign the commit should be split.

| Type       | When to use                                                                          |
|------------|--------------------------------------------------------------------------------------|
| `feat`     | A new user-visible feature or capability.                                            |
| `fix`      | A bug fix.                                                                           |
| `docs`     | Documentation-only changes (README, code comments, doc-site content).                |
| `style`    | Formatting, whitespace, missing semicolons — no behaviour change.                    |
| `refactor` | Code change that neither fixes a bug nor adds a feature (rename, extract, restructure). |
| `perf`     | A change that improves performance.                                                  |
| `test`     | Adding, fixing, or restructuring tests.                                              |
| `build`    | Build system, packaging, or dependency changes (Cargo, npm, Make, Bazel, ...).       |
| `ci`       | CI configuration changes (GitHub Actions, GitLab CI, Buildkite, ...).                |
| `chore`    | Routine maintenance that doesn't fit elsewhere — bumping a lockfile, tidying scripts. |
| `revert`   | Reverts a previous commit. Body should reference the reverted hash.                  |

## Scope

The scope is a noun in parentheses naming the part of the codebase that
changed. Use lowercase, keep it short, and prefer terms that already appear
in the repo (package name, module name, subsystem). Examples:

- `feat(auth): ...`
- `fix(parser): ...`
- `refactor(api): ...`
- `ci(release): ...`

Skip the scope when the change is genuinely cross-cutting, or when the repo
doesn't use scopes in its existing log.

## Breaking changes

Mark breaking changes in **two** places:

1. A `!` immediately after the type/scope: `feat(api)!: drop /v1 routes`.
2. A `BREAKING CHANGE: ...` trailer in the footer describing the impact and
   the migration path.

Both signals are needed because different tools key on different ones —
release-note generators tend to read the trailer, while quick scanners of
`git log --oneline` rely on the `!`.

## A note on multiple types in one commit

If you find yourself reaching for `chore: misc` or stacking two types
("feat+fix"), the commit is doing too much. Suggest splitting it:

```
git reset HEAD~        # un-stage the combined commit
git add -p             # stage one logical change at a time
```

Each commit should pass the "if applied, this commit will ___" test on its
own.
