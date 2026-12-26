# Contributing

## Setup

Python 3.11 or 3.12, and Node.js 20.19 or newer for the pages. Tests bring their own PostgreSQL.

```bash
python -m venv .venv && .venv/bin/pip install -e '.[dev]'
git config core.hooksPath .githooks    # checks commit messages
scripts/check.sh                       # everything a change must pass
```

### Live reload with Docker

Set `COMPOSE_FILE=compose.yaml:compose.dev.yaml` in `.env` and run `docker compose up -d --build --wait` once. From then on the running demo follows the files in this folder:

- `frontend/src/`: the browser updates by itself.
- `src/` and `examples/`: the server starts again within seconds. Reload the page after that.
- Dependencies, `frontend/index.html` and `frontend/vite.config.ts`: run the command again.

The pages then come from Vite, without the content security policy of the real server. Before a release, try them once without `COMPOSE_FILE`.

## Branches

```
feat/*  fix/*  docs/*  ──►  dev  ──(pull request)──►  main  ──►  sample server
                             ▲                          │
                             └────── hotfix/* ◄─────────┘
```

| Branch | Rule |
|---|---|
| `main` | What the sample server runs. Changes only through a pull request from `dev` or `hotfix/*`, approved by the owner |
| `dev` | Finished work. `scripts/check.sh` must always pass here |
| `feat/*` `fix/*` `docs/*` `refactor/*` `chore/*` | One task each, started from `dev`, merged back within days |
| `exp/*` | Experiments. Never merged: redo what worked on a proper branch |
| `hotfix/*` | Urgent repair of the sample server. Starts from `main`, then goes into `main` **and** `dev` |

Names are short, lower case and in English: `feat/filter-values`.

- Merge a branch into `dev` with `git merge --no-ff`, so the task stays visible as one unit.
- Merge pull requests into `main` with a merge commit. Squashing would make `dev` and `main` drift apart.
- GitHub runs the checks and starts the Docker demo for `dev`, `main` and every pull request (`.github/workflows/check.yml`). `main` accepts a pull request only when all of them pass, and refuses direct pushes, also from the owner.
- Never force-push `dev` or `main`, and never move a published tag.
- A documentation fix or a one-commit repair may go straight to `dev`.

## Worktrees

Work that runs at the same time gets its own folder, so nobody changes files under someone else:

```bash
git worktree add .worktrees/filter-values -b feat/filter-values dev
# ... work, check and commit inside .worktrees/filter-values ...
git switch dev && git merge --no-ff feat/filter-values && scripts/check.sh
git worktree remove .worktrees/filter-values && git branch -d feat/filter-values
```

The main folder stays on `dev`. All worktrees share its `.venv`. Each one installs its own `frontend/node_modules`, which `scripts/check.sh` does on the first run. After changing dependencies, install again.

## Commits

```
<type>(<scope>): <what changes>

<why, if it is not obvious>
```

- Types: `feat` `fix` `docs` `refactor` `perf` `test` `build` `ci` `chore` `revert`.
- Scopes: `model` `compiler` `postgres` `mcp` `builder` `ask` `dashboards` `reports` `users` `web` `store` `cli` `i18n` `docker` `deploy` `agents`. Leave it out if several apply.
- English, imperative, at most 100 characters, no full stop: `fix(builder): keep a measure's currency`.
- One commit does one thing, together with its tests and documentation.
- Breaking changes to the model file, MCP tools or stored data: add `!` and a `BREAKING CHANGE:` paragraph that says how to migrate.
- Work written with an AI ends with that tool's `Co-Authored-By:` line.
- Never commit `.env`, credentials, real business data or customer names. This repository is public.
- Do not skip the hook with `--no-verify`.

## Releases

1. On `dev`: set the version in `pyproject.toml` and commit `chore: release X.Y.Z`.
2. Open a pull request from `dev` to `main`. After it is merged the sample server redeploys.
3. Check the sample server, then tag `main`: `git tag -a vX.Y.Z -m "..."` and push the tag.

Until 1.0, breaking changes raise Y and everything else raises Z.
