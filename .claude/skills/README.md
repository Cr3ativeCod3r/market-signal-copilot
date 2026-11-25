# Project skills

| Skill | Source | Notes |
|---|---|---|
| `fastapi-expert` | [Jeffallan/claude-skills](https://github.com/Jeffallan/claude-skills) `plugin/skills/fastapi-expert` @ `d98d06e` (MIT) | Fixed the invalid `pydantic.model_config` import (now `ConfigDict`). Removed the Django migration reference. Added project overrides at the top. |
| `code-documenter` | [Jeffallan/claude-skills](https://github.com/Jeffallan/claude-skills) `plugin/skills/code-documenter` @ `d98d06e` (MIT) | Unchanged. |
| `adr-writer` | own | Writes ADRs tied to `DDIA_PLAYBOOK.md`. |
| `readme` | [albertogrande/readme-skill](https://github.com/albertogrande/readme-skill) `skills/readme` @ `ea95263` (MIT) | Unchanged. The upstream research log linked from `references/sources.md` isn't vendored. License is in the skill folder. |
| `git-commit-message` | [stefanholdermans/git-commit-message](https://github.com/stefanholdermans/git-commit-message) @ `247ce23` (MIT) | Added project overrides at the top (`DDIA:` trailer, scopes, secret/PDF check). License is in the skill folder. |

Code review uses Claude Code's built-in `/code-review` and `/simplify`. No extra skill is needed.

On conflicts, precedence is: `DDIA_PLAYBOOK.md` > `CLAUDE.md` > these skills.

License for the vendored skills: `LICENSE-jeffallan-claude-skills`.
