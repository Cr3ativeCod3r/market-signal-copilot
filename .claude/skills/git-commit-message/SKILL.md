---
name: git-commit-message
description: >-
  Use this skill whenever the user asks for help writing a Git commit
  message, asks Claude to commit staged changes, or asks what to call a
  commit. Trigger phrases include "write a commit message", "commit this",
  "what should I name this commit", "draft a commit", "help me commit",
  and "stage and commit". Trigger even when the user does not say the words
  "commit message" explicitly — any moment where they have changes ready to
  land in Git is in scope. The skill produces a Conventional Commits style
  message (type(scope) followed by a colon and subject) that follows the
  widely-recommended rules: subject under 50 characters with a 72-character
  hard cap, imperative mood, no trailing full stop, blank line before the
  body, body wrapped at 72 columns, and a body that explains the what and
  the why rather than the how. Default to Conventional Commits unless the
  repository's existing log clearly follows a different convention, in
  which case mirror that style.
---

# Git commit message

> **Project overrides (market-signal-copilot).** These take precedence over anything below:
> 1. Messages are in English, using Conventional Commits.
> 2. When a commit implements a `DDIA_PLAYBOOK.md` idea, add a trailer `DDIA: ch<N> <idea>` (e.g. `DDIA: ch9 fencing tokens`). Keep the subject short and don't put the DDIA reference in it.
> 3. Preferred scopes: `ingestion`, `providers`, `features`, `signals`, `backtest`, `risk`, `llm`, `api`, `web`, `db`, `worker`, `infra`, `ci`, `docs`, `adr`.
> 4. Before staging, check that no `*.pdf`, `.env`, secrets, raw data or Parquet files are included. Abort and warn if any are.
> 5. Commit only when the user asks. End the message with the attribution trailer required by the current session instructions, if any.

Use this skill whenever someone asks to write, draft, or "name" a Git commit,
or whenever they have staged changes ready to land. The job is to produce one
clean, well-formed commit message — not to commit silently on their behalf.

## Workflow

1. **Look at what is actually being committed.** Run, in this order:
   - `git diff --staged --stat` for a file-level overview, then
   - `git diff --staged` to read the substantive changes.

   If nothing is staged, do **not** invent a message from filenames or the
   working tree. Ask whether to (a) inspect the unstaged diff with
   `git diff` for context, or (b) `git add` something first. The whole point
   of a commit message is to summarise what is in the commit — guessing
   defeats it.

2. **Sample the repository's house style.** Run `git log -20 --oneline` and
   skim a couple of full messages with `git log -3 --no-merges`. If the log
   clearly follows a non-Conventional convention (e.g. plain sentences, or a
   ticket-prefix like `[PROJ-123]`), mirror it. Otherwise use Conventional
   Commits, described below.

3. **Draft the message** using the subject, body, and footer rules below.

4. **Show the message before anything is committed.** Print the full proposed
   message in a fenced code block so it can be copied verbatim, then offer the
   exact `git commit` invocation (a heredoc or `-F -` is cleaner than chained
   `-m` flags when there is a body). Wait for confirmation before running the
   commit yourself.

## Subject line

The subject is the most-read part of the commit. It shows up in `git log
--oneline`, GitHub PR lists, blame views, IDE annotations, and bisect output.
Treat it as a one-line headline.

Rules:

- **Format:** `type(scope): subject`, with the scope optional. Pick a type
  from [references/conventional-commits.md](references/conventional-commits.md).
  Use a scope when there is a natural one (a package, module, area of the
  codebase, e.g. `auth`, `parser`, `ci`), and skip it when there isn't.
- **Length:** aim for **≤ 50 characters**; **72** is the hard ceiling. Most
  Git tooling truncates beyond that. If you can't say it in 72, the rest
  belongs in the body, not in a longer headline.
- **Mood:** **imperative**. Write "add", "fix", "remove" — not "added",
  "fixes", or "removing". The "if applied" test is the easiest check: a good
  subject completes the sentence "If applied, this commit will ___".
  So `add Redis caching` works; `added Redis caching` does not.
- **Case:** keep the type lowercase; sentence-case the subject after the
  colon (`feat(api): add rate limiting`, not `feat(api): Add rate limiting`).
  If the existing log capitalises differently, follow the log.
- **No trailing period.** The subject is a title, not a sentence.

## Body

A body is optional but worth writing whenever the diff isn't self-evident
from the subject — which is most non-trivial changes.

- **Separate from the subject with a single blank line.** Git uses that blank
  line to distinguish the summary from the body, so tools that show only the
  summary don't accidentally include body text.
- **Wrap at 72 columns.** This keeps the message readable in `git log`, in
  email, and on hosted Git UIs that don't soft-wrap.
- **Explain the *what* and especially the *why*.** The diff already records
  the *how*. What is helpful months later is: what problem was being solved,
  what alternative approach was considered and rejected, and what context the
  future reader (often the author themselves) won't have.
- Paragraphs or bullets are both fine. Bullets are useful when several
  independent points need to land.

## Footer

The footer holds machine-readable trailers, separated from the body by a
blank line. The ones that matter most:

- `BREAKING CHANGE: <description>` — required whenever the change breaks
  backwards compatibility. The subject must also carry a `!` after the
  type/scope, e.g. `feat(api)!: drop legacy auth`. Tooling (release notes,
  semver bumps) keys on both signals.
- Issue references: `Refs: #123`, `Fixes: #123`, `Closes: #123`. The latter
  two close the referenced issue when the commit lands on the default
  branch on GitHub/GitLab.
- `Co-authored-by: Name <email@example.com>` for pair- or mob-authored work.

## Worked examples

A small fix, no body needed:

```
fix(parser): handle trailing commas in JSON5 input
```

A feature with a body that justifies the change:

```
feat(auth): add JWT refresh-token flow

The previous flow forced a re-login every 15 minutes, which made the
mobile experience painful. Refresh tokens are now issued alongside the
access token and rotated on each use, so a stolen refresh token is
invalidated as soon as the legitimate client refreshes again.

Refs: #482
```

A breaking change, with both signals set:

```
refactor(api)!: drop v1 endpoints

BREAKING CHANGE: /v1/* is removed. Clients must migrate to /v2/*; the
request and response shapes are unchanged except for pagination, which
now uses cursors instead of offsets.
```

Counter-examples and why they fail:

- `Fixed bug` — past tense, no scope, no information. After a week, no one
  knows which bug.
- `Update files.` — vague, trailing period, doesn't survive the "if applied"
  test ("If applied, this commit will Update files." reads as nonsense).
- `feat: added a new endpoint that returns the list of active users for the admin panel and also fixed a small bug in the pagination`
  — way over 72 characters, past tense, two unrelated changes in one commit,
  no body. Suggest splitting the commit.

## Final checks before handing the message back

Run through this list once before presenting the message:

- Subject ≤ 50 chars (≤ 72 if unavoidable), imperative, no period.
- Type prefix matches the dominant change in the diff. If the diff genuinely
  spans two unrelated changes, say so and suggest splitting the commit
  rather than inventing a `chore: misc` umbrella.
- Body lines ≤ 72 columns and answer "why", not just "what".
- Breaking changes flagged in **both** the subject (`!`) and a
  `BREAKING CHANGE:` trailer.
- Issue references present when the diff is tied to a tracked issue.

If anything fails, fix it before presenting. The user should not have to
correct mechanical mistakes.
