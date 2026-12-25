# Metriglot

**One set of metrics. Any database. Any language.**

Metriglot is a semantic layer for AI agents. People define what "revenue" means once: tables, relationships and measures, much like the model view in Power BI. AI agents then pick measures and fields by name, and Metriglot writes the SQL.

[简体中文](README.zh-CN.md)

> **Status: 0.1, early development.** PostgreSQL only, model files only (no web UI yet). Not ready for production.

## Why

An agent that writes SQL against raw tables can give two people two different answers for the same metric. With Metriglot:

- **The agent never writes SQL.** It sends measure and field ids. Values are bound as parameters.
- **Undefined metrics are refused**, not improvised.
- **Totals stay correct.** Each fact table is aggregated before results are combined, and ratios are recomputed at every level.
- **The database enforces row access.** Metriglot refuses to run with a login that can bypass row-level security.

## Built for international use

- Labels, descriptions and synonyms per language, with fallback (`zh-TW` → `zh-CN` → default). Ids never change.
- Search works across every language in the model: `销售额` and `turnover` both find `revenue`.
- Error messages in English and Simplified Chinese. Add a language by adding one JSON file in `src/metriglot/locales/`.
- Days, weeks and months follow the model's time zone and first day of the week.
- Amounts in different currencies are never added together silently.

## Quick start

Requires Python 3.11+ and PostgreSQL.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e '.[dev]'

# Demo data (use a disposable database; this creates two logins)
psql "$ADMIN_DSN" -f examples/shop/seed.sql

export METRIGLOT_DSN='postgresql://metriglot_all@localhost/postgres'
metriglot check examples/shop/model.yaml
metriglot query examples/shop/model.yaml \
  '{"measures": ["order_count", "refund_rate"], "time": {"grain": "month"}}'
```

The demo logins have no password. Set one if your server requires it.

## Model your own data

```bash
metriglot draft public > model.yaml   # propose tables, relationships and basic measures
metriglot validate model.yaml         # check the file
metriglot check model.yaml            # check it against the database
```

Always review a draft: it cannot know which orders count as revenue. See the [example model](examples/shop/model.yaml).

```yaml
measures:
  - id: revenue
    label: {en: Revenue, zh-CN: 营收}
    table: orders
    agg: sum
    column: amount
    where: [{field: orders.status, values: [paid]}]
  - id: average_order_value
    formula: "[revenue] / [order_count]"
```

## Connect an AI agent

Metriglot is an [MCP](https://modelcontextprotocol.io) server. Locally it runs over stdio:

```json
{
  "mcpServers": {
    "metriglot": {
      "command": "metriglot",
      "args": ["serve", "/path/to/model.yaml"],
      "env": {
        "METRIGLOT_DSN": "postgresql://...",
        "METRIGLOT_AUDIT_LOG": "/path/to/audit.jsonl"
      }
    }
  }
}
```

Tools: `search_model`, `describe_model`, `query`.

For HTTP, run `metriglot serve model.yaml --http` and connect to `http://127.0.0.1:8000/mcp`. There is no sign-in yet, so only expose it with demo data. See [hosting a free demo](docs/deploy-demo.md) ([中文](docs/deploy-demo.zh-CN.md)).

## Row access

Every model must state `row_security`:

- `enforced`: every table a measure aggregates must have PostgreSQL row-level security enabled, and the login must not be a superuser, have `BYPASSRLS` or own the table.
- `open`: everyone who can use this server may see all rows.

One server process uses one database login. Run one per access level for now.

## Development

Work on `dev` or a branch from it. `main` holds what the demo server runs: merge `dev` into `main` to release.

```bash
pytest          # uses an embedded PostgreSQL, or METRIGLOT_TEST_DSN (disposable superuser database)
ruff check . && ruff format --check .
```

See [design and roadmap](docs/design.md).

## License

[Apache License 2.0](LICENSE)
