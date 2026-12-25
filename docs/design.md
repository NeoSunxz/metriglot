# Design and roadmap

## Scope

Metriglot does modelling for AI, and nothing else.

| In scope | Out of scope |
|---|---|
| Tables, relationships, measures, synonyms, row access, versions | Reports, dashboards, charts |
| Safe query generation and execution | A general chat product: the Ask page only tries out the published measures |
| MCP access for any agent | Full DAX, Power Query, data pipelines |

## How a question is answered

```
question → AI agent → search_model / describe_model → query(ids, filters, time)
         → compile to SQL (sqlglot) → safety check → EXPLAIN cost check
         → read-only transaction, timeout, row limit → rows + audit entry
```

## Decisions

1. **Ids are ASCII and permanent; text is translated.** Renaming or translating a label never breaks a saved query.
2. **Aggregate, then combine.** Each fact table is aggregated alone, results are stacked with `UNION ALL` and regrouped. This avoids inflated totals and needs no `FULL JOIN`, which MySQL lacks.
3. **Many-to-one relationships only.** Relationships must point to a primary key. Several possible paths are an error, not a guess.
4. **Time belongs to the fact table.** `time` uses each measure's own date, so refunds are counted by refund date and orders by order date.
5. **Row access is the database's job.** A `WHERE` clause added by the application is not a security boundary.
6. **The builder never trusts the browser.** The server validates every change. Demo visitors can only use the schemas and row security of the published model, and nothing they do is stored.
7. **Rolling back adds a version.** History is never rewritten.
8. **Errors carry a stable code plus translated text**, so programs and people can both use them.

## Known limits

- The builder has one administrator and one draft. Two people editing at once overwrite each other.
- Failed sign-ins are limited for everyone together, so an attacker can delay the administrator.
- A published version reaches only the server process that published it. Restart the others.
- No accounts for individual people. The query log names the access key, or the administrator, but not the person behind an agent.
- The query log keeps the latest 10,000 entries of each store.
- The Ask page needs a DeepSeek or Claude key. Other services work only if they offer the Anthropic Messages API. The daily limit for demo visitors is counted in memory and starts again after a restart.
- Each query opens a new database connection.
- `min` and `max` work on numeric columns only.
- Filter values must match stored values. The agent cannot look them up yet.
- Results are JSON numbers, so amounts beyond about 15 significant digits lose precision.

## Roadmap

| Step | Content |
|---|---|
| 0.1 (now) | Core model, PostgreSQL, drafting, MCP over stdio and HTTP, English and Simplified Chinese |
| 0.2 (demo on `dev`) | Web app: pick tables, connect relationships, define measures, check numbers, publish and roll back, ask questions, access keys, query log, start from a database schema |
| 0.3 | User accounts and roles mapped to database logins, filter value lookup, connection pool |
| 0.4 | MySQL and Apache Doris, CSV and Excel import |
| 0.5 | Year-over-year and year-to-date, calculated columns, balances that cannot be summed over time |
| Later | SQL Server, ClickHouse, importing Power BI models, more interface languages |
