# Metriglot

**One set of metrics. Any database. Any language.**

Metriglot lets people ask questions about business data in their own words and get answers with charts, tables and the calculation behind every number. "Revenue" is defined once: tables, relationships and measures, much like the model view in Power BI. The AI then picks measures and fields by name, and Metriglot writes the SQL.

[简体中文](README.zh-CN.md)

> **Status: 0.1, early development.** PostgreSQL only, one data model for each server. Not ready for production.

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

The first start loads the demo data, which takes about a minute. Later starts add the days since then.

Everything you publish is kept until `docker compose down -v`, which deletes it. Only this computer can open the demo. To open it to your local network, set `METRIGLOT_HOST` in `.env`.

Without Docker, on Python 3.11 or 3.12, the demo brings its own database and deletes it when it stops:

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e '.[dev]'
python scripts/demo.py
```

Building the pages needs Node.js 20.19 or newer: `cd frontend && npm ci && npm run build`.

Open the address and sign in as `admin` with that password, or try it as a visitor. The data belongs to a made-up outdoor retailer with 20 stores in four countries: sales, refunds, visitors, targets, stock and advertising from January 2025 to yesterday, 38 measures, three dashboards and a finished report to start with. Several problems are hidden in it. The [example](examples/retail/README.md) lists questions to test an AI, with the answers.

There are three more companies, each with sales, finance and staff in one model. Set `METRIGLOT_EXAMPLE` in `.env` and run `docker compose up -d` again. Without Docker: `python scripts/demo.py 8000 manufacturer`.

| `METRIGLOT_EXAMPLE` | Company | Also has |
|---|---|---|
| [`manufacturer`](examples/manufacturer/README.md) | Connectors, harnesses, sensors, three factories | Production, purchasing, stock, receivables |
| [`software`](examples/software/README.md) | Subscriptions in four regions and three currencies | Recurring revenue, support, cloud costs |
| [`clinics`](examples/clinics/README.md) | Eight clinics in five cities | Appointments, insurance claims, doctors |

Each company keeps its own chats, dashboards and reports when you switch. Users and settings are shared. A member needs a database login that the company has, so choose it again under Users.

**For everyone**

- **Chat**: ask, follow up, edit a question, stop an answer. Earlier chats are kept and can be searched, pinned and renamed. Each answer shows charts and tables between its sentences, and every step behind it: what the AI thought, looked up and queried. Results switch between chart, table and pivot table, with the SQL and a download as Excel, CSV or picture. Paste a screenshot or a table from Excel, or attach a file, to check it against the data. Save questions you ask often. An answer goes on when you leave the page, and a notice tells you when it is done.
- **Dashboards**: numbers, charts and tables that are always current. Compare with the period before or the year before, filter by any field, and click a bar to filter the rest. Build them on the page or from a chat. Everyone sees only the rows they may see.
- **Reports**: documents to read and pass on, with a summary, findings, conclusions and recommendations. Ask for one in a chat, or turn a chat into one. It opens next to the chat, where you can say what to change and go back to the version before. Or edit the text yourself, add figures and export a PDF or a PowerPoint file with charts you can still edit. The AI writes the text, but it cannot write numbers into figures: those come from its queries and stay as they were. A report is private until its author shares it. Readers then see all numbers in it, whatever their own access. For people without an account, create a link that ends after a time you choose.
- **Data dictionary**: what each measure means and how it can be split.

**For administrators**

- **Overview**: questions, people, cost in tokens, failures, and questions that found no data.
- **Data model**: choose tables, connect them, define measures as a sentence, compare with known numbers, publish, go back.
- **Users**: people sign in with their own name. Each one is tied to a database login that decides which rows they see.
- **Settings**: default model, daily limits for questions and tokens, notes about your business, questions on the start page, and whether members may create links to reports that need no account. Administrators always may.
- **Feedback** and **query log**: what people thought of the answers, who asked what, and the SQL that ran.
- **Connect other AI**: the address for other agents, and access keys that decide which rows each one sees.

Questions need `DEEPSEEK_API_KEY`, `OPENCODE_API_KEY` for [OpenCode](https://opencode.ai/docs/console/), or `ANTHROPIC_API_KEY` for Claude, set before the start. They are billed to that key.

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
export METRIGLOT_STORE_DSN='postgresql://...'   # may create the "metriglot" schema for models, users, chats and the log
export METRIGLOT_ADMIN_PASSWORD='at least 12 characters'
metriglot serve --schema public --http
```

If your tables have no row-level security, queries are refused until you choose **Everyone sees all rows** under **Data model → Tables → Basics**.

Or write the model as a file:

```bash
metriglot draft public > model.yaml   # propose tables, relationships and basic measures
metriglot validate model.yaml         # check the file
metriglot check model.yaml            # check it against the database
```

Always review a draft: it cannot know which orders count as revenue. See a [small model](examples/shop/model.yaml) and a [complete one](examples/retail/model.yaml).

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

In a formula, a sum without rows counts as 0, so revenue minus refunds also works where nothing was refunded.

Codes in the data can have names. People and AI then see "Germany", and queries still use `DE`:

```yaml
- id: country
  column: country
  values: {DE: {en: Germany, zh-CN: 德国}, FR: {en: France, zh-CN: 法国}}
```

Levels such as staff, stock or money owed are recorded again and again, often for each month. With `balance: true`, a measure takes the last date of the period instead of adding them up. The time field of its table must be a date:

```yaml
- {id: headcount, table: staff_by_month, agg: count, balance: true}
```

A measure can say whether more is good with `better: higher` or `better: lower`. Dashboards then colour changes.

`questions` lists what the start page suggests, each in several languages. Administrators can replace them in the settings.

### In the browser

`metriglot serve model.yaml --http` opens an existing file in the web app. Agents use a newly published version at once, and old versions can be restored.

| Setting | Meaning |
|---|---|
| `METRIGLOT_ADMIN_PASSWORD` | Turns on the web app. The password of the user `admin`, who adds the others. AI agents then need an access key |
| `METRIGLOT_STORE_DSN` | A login that may create the `metriglot` schema. Required for the web app |
| `METRIGLOT_COMPARE_DSNS` | Optional. More business logins, separated by spaces. Each user and access key gets one of them |
| `DEEPSEEK_API_KEY` | Needed to ask questions, with DeepSeek. Questions and query results are sent to it |
| `OPENCODE_API_KEY` | Optional. The same through OpenCode, which passes the data on to the provider of the model. Billed by use |
| `OPENCODE_PLAN` | Optional. `go` uses the Go subscription of that key instead. OpenCode [describes Go](https://opencode.ai/docs/go/#where-can-i-use-it) as made for coding agents and watches for abuse, so keep it to yourself and your team, not a public demo |
| `ANTHROPIC_API_KEY` | Optional. The same with Claude. If several keys are set, the first one in this table is used |
| `METRIGLOT_AI_MODEL` | Optional. The first default: `deepseek-flash`, `deepseek-v4.1-flash` with OpenCode, or `claude-opus-5-5` with Claude. Administrators can change it in the app; with OpenCode they see its current models and prices there. For harder questions try `deepseek-v4-pro` |
| `METRIGLOT_AI_DAILY_LIMIT` | Optional. Questions a day for all demo visitors together, default 100 |
| `--demo` | Anyone may ask questions, save dashboards and reports, try changes to the model without saving them, and connect agents without a key. Their chats, dashboards and reports are deleted after 7 days. Demo data only |

The model file is version 1, and follows the file at each start. Once somebody publishes a version in the app, that one is used and changes to the file are ignored. The server says so when it starts.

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

Tools: `search_model`, `describe_model`, `find_values`, `query`.

For HTTP, run `metriglot serve model.yaml --http` and connect to `http://127.0.0.1:8000/mcp`. With an administrator password, agents must send an access key from the **Connect other AI** page as a bearer token. Without a password or with `--demo`, anyone who can reach the server can query it. See [hosting a free demo](docs/deploy-demo.md) ([中文](docs/deploy-demo.zh-CN.md)).

## Row access

Every model must state `row_security`:

- `enforced`: every table a measure aggregates must have PostgreSQL row-level security enabled, and the login must not be a superuser, have `BYPASSRLS` or own the table.
- `open`: everyone who can use this server may see all rows.

Each user and each access key has one of the configured database logins. Several people can share a login when they may see the same rows.

## Development

`scripts/check.sh` runs every check, with its own PostgreSQL. For the pages, run `python scripts/demo.py`, then `npm run dev` in `frontend/`. Set `METRIGLOT_TEST_DSN` to use a disposable superuser database instead. Setup, branches and commit rules: [CONTRIBUTING.md](CONTRIBUTING.md).

See [design and roadmap](docs/design.md).

## License

[Apache License 2.0](LICENSE)
