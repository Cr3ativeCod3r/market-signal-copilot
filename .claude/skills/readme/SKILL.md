---
name: readme
description: Generate or review a README following state-of-the-art practices. Use when creating a README from scratch, improving or restructuring an existing README, choosing badges, or auditing a README against best-practice checklists.
argument-hint: "[generate|review] [path/to/README.md]"
---

# README standard

You generate or review READMEs against a researched, cited knowledge base. All
substance lives in `references/` and `templates/` — read the files listed for
your mode; do not work from memory of "typical" READMEs.

## Step 0 — Pick a mode

- **generate** — no README exists, or the user wants one written/rewritten from scratch.
- **review** — a README exists and the user wants it audited or improved.

If the arguments don't say, infer from context: an existing non-trivial README
means review; absent or placeholder README means generate. Improving a weak
existing README = review first, then apply fixes.

## Step 1 — Classify the project

Read `${CLAUDE_SKILL_DIR}/references/project-types.md`, then inspect the repo
(manifests, directory layout, entry points) and pick ONE primary type:

| Type | Template |
|---|---|
| Library / package | `templates/library.md` |
| CLI tool | `templates/cli-tool.md` |
| Web app / self-hosted app | `templates/web-app.md` |
| API / service / framework | `templates/api-service.md` |
| Research / data project | `templates/research-data.md` |
| Tiny project / not sure | `templates/minimal.md` |

## Step 1b — Load the active style profile

Read `${CLAUDE_SKILL_DIR}/preferences/about.md`, then look for a profile in this
order and use the first found: a path named in the invocation → the target
project's `.claude/readme-preferences.md` → `~/.claude/readme-preferences.md` →
none (use the standard's neutral voice). A profile shapes voice and formatting
only; the standard's correctness rules below always win.

## Step 2a — Generate

Read, in order:
1. `${CLAUDE_SKILL_DIR}/references/anatomy.md` — section order and which sections this project type requires
2. `${CLAUDE_SKILL_DIR}/templates/<type>.md` — the starting skeleton
3. `${CLAUDE_SKILL_DIR}/references/section-guide.md` — per-section writing rules
4. `${CLAUDE_SKILL_DIR}/references/badges.md` — which badges this project earns, ordering, syntax

Hard rules:
- **Never invent facts.** Every command, feature, version, and badge must be
  verified against the actual codebase (run `--help`, read the manifest, check
  CI config). A README that lies is worse than no README.
- Omit sections the project can't fill honestly (no "Roadmap: TBD" stubs).
- Skip badges that would be red or "unknown" on day one.
- Write the one-liner before everything else; if you can't state what the
  project does and for whom in one sentence, ask the user.

Then shape the prose to the active style profile (Step 1b): correctness first,
taste second. If a profile rule would drop required content, keep the content and
restructure to honor the profile's spirit.

## Step 2b — Review

Read:
1. `${CLAUDE_SKILL_DIR}/references/checklist.md` — the scored rubric
2. `${CLAUDE_SKILL_DIR}/references/anti-patterns.md` — named failure modes

Produce a report with: overall score per the checklist's scheme, the top 3–5
highest-impact fixes first (ranked by reader impact, not section order), each
finding tied to a checklist item or named anti-pattern, and concrete replacement
text for the worst offender. Verify claims in the README against the repo —
stale install commands and dead links are findings, not style notes.

If a style profile is active (Step 1b), add a separate **Style profile adherence**
section after the score: each profile rule marked met / not met, with a concrete
rewrite for the biggest miss. Keep it out of the numeric score — taste is not
sourced, so it never moves the objective rubric.

## Step 3 — Always apply agent-era rules

Read `${CLAUDE_SKILL_DIR}/references/ai-readers.md` and apply it in both modes:
READMEs are now executed by coding agents as much as read by humans. Key
implications: copy-pasteable commands, no agent instructions inlined in the
README (link to AGENTS.md if present), non-obvious constraints stated explicitly.

## Step 4 — Sync the repo "About"

The README one-liner and the GitHub **About** description are the same sentence
in two places (Identity: they must match). The README file is only half the job.

- **generate / fixing:** after writing the one-liner, set the repo description to
  match, shaped by the active profile's **About** rule (Step 1b; defaults to the
  tagline rule). If `gh` is available: `gh repo edit <owner/repo> --description "<one-liner>"`.
  If not, tell the user the exact text to paste into **About**. When the repo has
  a live site (GitHub Pages, deployed app), offer to set the homepage URL and a
  few topics too — but only the description is required.
- **review:** fetch the current description (`gh repo view <owner/repo> --json description`)
  and compare it to the README one-liner. A mismatch (or an empty About) is an
  Identity finding, not a nice-to-have. Local clones don't expose this — you must
  query the repo.

## Output

- **generate**: write `README.md` at the repo root (or the path given), sync the
  About description (Step 4), then summarize which sections you included, which
  you omitted and why, and the description you set.
- **review**: present the report, including any README↔About mismatch; only edit
  the README or the description if the user asked for fixes, not just an audit.
