# Metriglot

A semantic layer: people define measures once, AI agents query them in any language. Modelling only. No reports, dashboards or charts. Scope, decisions and roadmap: `docs/design.md`.

`AGENTS.md` links to this file. Branches, commits and releases: read `CONTRIBUTING.md` before the first commit.

## Commands

```bash
scripts/check.sh                      # lint, format, JavaScript syntax, all tests
scripts/check.sh tests/test_ask.py    # the same with some of the tests
python scripts/demo.py                # complete demo without Docker
docker compose up -d --build --wait   # complete demo with Docker, needs .env
```

## Code areas

| Area | Files | Tests |
|---|---|---|
| core | `model.py` `formula.py` `compiler.py` `engine.py` `postgres.py`, `examples/` | `test_model` `test_compiler` `test_postgres` `test_example` |
| service | `builder.py` `store.py` `routes.py` `server.py` `tools.py` `assistant.py` `cli.py` | `test_builder` `test_ask` `test_http` |
| web | `web/` | `node --check`, then try it in a browser |
| shared | `i18n.py`, `locales/`, `pyproject.toml`, READMEs, `docs/`, Docker and deploy files | all |

Source files are in `src/metriglot/`. `tools.py` must not use `from __future__ import annotations`: tool schemas are built from the real types.

## Rules that must hold

1. Every query is compiled from the model and passes the safety check, the cost check, a read-only transaction, the timeout, the row limit and the audit entry. No other way to run SQL for a user or an agent.
2. Row access is enforced by the database login, never by a `WHERE` clause we add.
3. Amounts in different currencies are never added together silently. A wrong number is worse than an error.
4. Ids never change. Labels, descriptions and synonyms are translated.
5. The server does not trust the browser and validates every change again.
6. Errors have a stable code. A new code or page text goes into **every** language file in the same commit.
7. Access keys are stored as hashes only. Credentials and AI provider messages never reach logs, pages or tests.
8. Examples use invented data. The repository is public.

## Working style

- Smallest change that solves the task. No unrequested features, options or abstractions. Match the code around it.
- New behaviour comes with a test that fails without it.
- Leave other people's uncommitted changes alone.
- Report what really ran, with its output. Say what was not tested.

## Working with several agents

The main session coordinates: it clarifies the task, writes task cards, merges, and talks to the owner. Agents are in `.claude/agents/`.

| Agent | Does | Writes to |
|---|---|---|
| `core-dev` | Modelling, SQL, safety, PostgreSQL | core |
| `service-dev` | Web API, MCP, Ask, keys, storage, command line | service |
| `web-dev` | Pages and their texts | web |
| `docs-writer` | English and Chinese documentation | READMEs, `docs/` |
| `verifier` | Runs checks and reports | nothing |
| `reviewer` | Correctness, security and rules before a merge | nothing |

1. **Small tasks stay in the main session.** Use agents when a task spans areas or parts can run at the same time.
2. **Write a task card for each agent**: goal, folder and branch, files it may change, contract, checks. When `service-dev` and `web-dev` work at the same time, the card fixes the API first: path, request, response, error codes.
3. **One agent, one worktree, one branch.** At most three write at the same time. Two agents never change the same file, except for adding their own keys to `locales/`.
4. Agents commit on their own branch. They never merge or push.
5. Order: develop → `verifier` → `reviewer` → `docs-writer` if behaviour changed → the main session merges into `dev`, runs `scripts/check.sh` again and pushes. After two failed repairs, stop and tell the owner.
6. **Ask the owner** before merging into `main`, releasing, adding a dependency, changing a rule above, or breaking the model file, MCP tools or stored data.
