---
name: adr-writer
description: Write or update an Architecture Decision Record (ADR) for market-signal-copilot, grounded in the DDIA playbook. Use when making a non-trivial architectural or technical decision, when a milestone in DDIA_PLAYBOOK.md section 5 lists an ADR to write, or when asked to "write an ADR", "document this decision", or "why did we choose X".
---

# ADR Writer

Writes ADRs in `docs/adr/` that tie every decision to a concrete idea from *Designing Data-Intensive Applications* (2nd ed.), as required by `DDIA_PLAYBOOK.md`.

## Workflow

1. **Read** `DDIA_PLAYBOOK.md`: the idea map (section 2), the ADR template (section 4) and the milestone mapping (section 5). Find the idea number and the planned ADR number. If the decision isn't in the playbook, use the next free number and add a row to the playbook's map.
2. **Check existing ADRs:** `ls docs/adr/`. Never reuse a number. If the decision replaces an old one, set the old ADR's status to `superseded by ADR-NNN`.
3. **Gather facts from the repo**, not from memory: real numbers (row counts, provider limits from config, measured latencies). Mark anything not yet measured as `TODO(measure)`. Never invent numbers.
4. **Write** `docs/adr/NNN-kebab-title.md` using the template below. Write it in English (recruiter-facing). Keep it to about 1 page.
5. **Link it:** add or update the row in the README table "Architecture: inspired by DDIA" (idea → code location → ADR link).
6. **Self-check** before finishing:
   - The `DDIA reference` has a chapter, section name and page.
   - There are at least 2 real alternatives, each with a concrete "why not".
   - "Evidence" points to an existing test, metric or script path, or to a `TODO` with a milestone.
   - "Revisit when" gives a measurable trigger.
   - The book is paraphrased, not quoted beyond short terms.

## Template

```markdown
# ADR-NNN: <Title>

- Status: proposed | accepted | superseded by ADR-XXX
- Date: YYYY-MM-DD
- DDIA reference: ch. X "<section>", p. NNN

## Context
<problem in this project, with numbers and constraints (e.g. provider rate limits)>

## Decision
<what we do, concretely, with code locations>

## Alternatives considered
| Option | Pros | Cons | Why not |
|---|---|---|---|

## Consequences
<what we gain, what we give up, what we must monitor>

## Evidence
<tests / metrics / scripts, with repo paths>

## Revisit when
<measurable trigger, e.g. "> 50M rows" or "> 1 event consumer">
```
