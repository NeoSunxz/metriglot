# Metriglot

**One set of metrics. Any database. Any language.**

Metriglot is a semantic layer for AI agents. People define what "revenue" means once: tables, relationships and measures, much like the model view in Power BI. AI agents then pick measures and fields by name, and Metriglot writes the SQL.

[简体中文](README.zh-CN.md)

> **Status: 0.1, early development.** PostgreSQL only. The web app is a demo with a single administrator. Not ready for production.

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

## Try the demo

With Docker:

```bash
cp .env.example .env            # set METRIGLOT_ADMIN_PASSWORD, and DEEPSEEK_API_KEY to ask questions
docker compose up -d --build --wait    # http://localhost:8090
```

Everything you publish is kept until `docker compose down -v`, which deletes it. Only this computer can open the demo. To open it to your local network, set `METRIGLOT_HOST` in `.env`.

Without Docker, on Python 3.11 or 3.12, the demo brings its own database and deletes it when it stops:

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e '.[dev]'
python scripts/demo.py
```

Open the address. The data is one made-up year of an international retailer, 6,000 orders.

- **Model**: choose tables, connect them, define measures as a sentence, compare with known numbers, publish.
- **Ask**: put a question to DeepSeek or Claude and see the measures, rows and SQL behind each number. Set `DEEPSEEK_API_KEY` before starting the demo to switch this on, or `ANTHROPIC_API_KEY` for Claude. Questions are billed to that key.
- **Connect AI**: the address for other agents, and access keys that decide which rows each one sees.
- **Query log**: who asked what, and the SQL that ran.

Anyone can try changes, which stay in their browser. Sign in with the administrator password to save, publish, create keys and read the log.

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

Start in the browser, without a model file. Metriglot proposes a first version from a database schema, and you correct it there:

```bash
export METRIGLOT_DSN='postgresql://...'         # a read-only login for the business data
export METRIGLOT_STORE_DSN='postgresql://...'   # may create the "metriglot" schema for drafts, keys and the log
export METRIGLOT_ADMIN_PASSWORD='at least 12 characters'
metriglot serve --schema public --http
```

If your tables have no row-level security, queries are refused until you choose **Everyone sees all rows** under **Tables → Basics**.

Or write the model as a file:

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

### In the browser

`metriglot serve model.yaml --http` opens an existing file in the web app. Agents use a newly published version at once, and old versions can be restored.

| Setting | Meaning |
|---|---|
| `METRIGLOT_ADMIN_PASSWORD` | Turns on the web app for one administrator. AI agents then need an access key |
| `METRIGLOT_STORE_DSN` | A login that may create the `metriglot` schema. Required with a password |
| `METRIGLOT_COMPARE_DSNS` | Optional. More business logins, separated by spaces. Questions and access keys can use any of them |
| `DEEPSEEK_API_KEY` | Optional. Switches on the Ask page with DeepSeek. Questions and query results are sent to it |
| `ANTHROPIC_API_KEY` | Optional. The same with Claude. DeepSeek is used when both are set |
| `METRIGLOT_AI_MODEL` | Optional. Default `deepseek-flash`, or `claude-opus-5-5` with Claude. For harder questions try `deepseek-v4-pro` |
| `METRIGLOT_AI_DAILY_LIMIT` | Optional. Questions a day for all demo visitors together, default 100 |
| `--demo` | Anyone may open the web app, try changes without saving, ask questions, and connect agents without a key. Demo data only |

The model file becomes version 1. After that, the published version in the store is used and later changes to the file are ignored.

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

For HTTP, run `metriglot serve model.yaml --http` and connect to `http://127.0.0.1:8000/mcp`. With an administrator password, agents must send an access key from the **Connect AI** page as a bearer token. Without a password or with `--demo`, anyone who can reach the server can query it. See [hosting a free demo](docs/deploy-demo.md) ([中文](docs/deploy-demo.zh-CN.md)).

## Row access

Every model must state `row_security`:

- `enforced`: every table a measure aggregates must have PostgreSQL row-level security enabled, and the login must not be a superuser, have `BYPASSRLS` or own the table.
- `open`: everyone who can use this server may see all rows.

Each access key, and each question on the Ask page, uses one of the configured database logins. There are no accounts for individual people yet.

## Development

`scripts/check.sh` runs every check, with its own PostgreSQL. Set `METRIGLOT_TEST_DSN` to use a disposable superuser database instead. Setup, branches and commit rules: [CONTRIBUTING.md](CONTRIBUTING.md).

See [design and roadmap](docs/design.md).

## License

[Apache License 2.0](LICENSE)
