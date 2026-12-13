# jarvis-shared

A small, model-agnostic way to run many AI coding sessions as one organisation: one general PM, one PM per
client or project, and workers below them. It uses plain files and tmux, so any better model or tool can be
dropped in later.

| Level | Name | What it is |
|---|---|---|
| General PM | **Alpha** | The boss session (tmux `alpha`). You talk to it. It routes work down. |
| Project PM | **Beta** | One Claude Code session per client (tmux `pm-<tag>`), with its own inbox and role file. |
| Everything below | **Gamma** | Builder, researcher, reviewer and verifier agents, and background workers. |

## How a task flows
1. You tell Alpha what you want and how you will know it is done.
2. Alpha opens a loop and runs `bin/pm assign <tag> "<task>" --done "<done when>"`. The task lands in `pm/<tag>/inbox.md`.
3. If that Beta is idle, Alpha wakes it with one line. A Beta only starts when it has work.
4. The Beta works the task, updates its loop, and closes it only after a check passes (`bin/loop done N`).

## Quick start
```bash
export PM_HOME=$PWD                      # where loops.md, state/ and pm/ live
cp -r pm/example pm/acme                 # or: bin/pm new acme ~/projects/acme "Acme" "what this PM owns"
touch state/use.clientpms                # master switch for the PM layer (absent = off)
bin/pm list
bin/pm assign acme "Do the thing" --done "the thing works"
bin/pm start acme                        # needs tmux and the `claude` CLI
python3 -m unittest discover tests       # or: pytest tests
```
Set `active: yes` in `pm/<tag>/role.md` before starting a Beta. A new Claude Code folder asks once whether you
trust it; `bin/pm start` reports "STARTED BUT WAITING" until you answer.

## Safety
- `state/use.clientpms` off = nothing starts. A `STOP` file blocks new starts.
- A Beta sees and changes only its own loops. Only Alpha assigns, starts and creates Betas.
- Betas never type into other sessions. Alpha types one wake line, only after `assign`.
- Environment: `PM_HOME`, `PM_BOSS_SESSION` (default `alpha`), `PM_TMUX`, `PM_CLAUDE`, `PM_NUDGE=0` (no wake line).

## Optional pieces not included
`pm/PM.md` mentions a job runner (`bin/job`), brief templates, a status-note hook and named worker agents.
They are not part of this repo: skip those steps or add your own. Pull requests that add generic versions are welcome.

## Contributing
See CONTRIBUTING.md. Better models and tools are expected: keep the interfaces small and the files plain.

MIT licensed.
