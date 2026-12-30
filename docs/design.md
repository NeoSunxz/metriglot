# Design and roadmap

## Scope

Metriglot is a complete product for asking questions about business data. Its core is the model that people define.

| In scope | Out of scope |
|---|---|
| Tables, relationships, measures, synonyms, row access, versions | Full DAX, Power Query, data pipelines |
| Chat with charts and tables, history, feedback | Free-form dashboard design |
| Dashboards: saved queries that run again for each reader | SQL written by an AI |
| Reports: written analyses whose numbers stay | |
| Users, settings, usage, query log | |
| MCP access for any agent | |

## How a question is answered

```
question → AI agent → search_model / describe_model / find_values → query(ids, filters, time)
         → compile to SQL (sqlglot) → safety check → EXPLAIN cost check
         → read-only transaction, timeout, row limit → rows + audit entry
```

## Decisions

1. **Ids are ASCII and permanent; text is translated.** Renaming or translating a label never breaks a saved query.
2. **Aggregate, then combine.** Each fact table is aggregated alone, results are stacked with `UNION ALL` and regrouped. This avoids inflated totals and needs no `FULL JOIN`, which MySQL lacks.
3. **Many-to-one relationships only.** Relationships must point to a primary key. Several possible paths are an error, not a guess.
4. **Time belongs to the fact table.** `time` uses each measure's own date, so refunds are counted by refund date and orders by order date.
5. **Row access is the database's job.** A `WHERE` clause added by the application is not a security boundary.
6. **The builder never trusts the browser.** The server validates every change. Demo visitors can only use the schemas and row security of the published model, and their changes to a model are not stored.
7. **Rolling back adds a version.** History is never rewritten.
8. **Errors carry a stable code plus translated text**, so programs and people can both use them.
9. **Dashboards store questions, not numbers.** Each reader runs them with their own database login, so sharing a dashboard never shares rows. A card that cannot follow a filter says so.
10. **Reports store numbers, but nobody can type them.** A report is a document about one moment, so it keeps its results. A figure names a result that the server queried. Neither the AI nor the browser can send other rows. Sharing shows readers the numbers of the author, so the page asks first, and only the author can edit.
11. **An answer belongs to the server, not to the page.** It is written in the background and stored at the end. The page only watches it, so closing the page does not lose anything. Several pages can watch the same answer.
12. **Limits for one answer:** 40 rounds, 15 minutes, and a limit on how much the AI reads. The oldest results are shortened first. They stay complete for the reader.
13. **Attached tables are data, not text to calculate with.** The server matches an attached table with a query result and works out differences and shares. Rows that match nothing are named, not dropped in silence. Pictures only go to models that can read them.
14. **A link to a report shows the report and nothing else.** It works without an account, so it always ends, and only its hash is stored. The page behind it has no SQL and cannot ask questions. A link stops when its author loses the right to make one. Members may only make links when an administrator allows it.
15. **A balance counts on one date for everyone.** Staff, stock and money owed take the last date with data in the period, before any filter. A store without rows on that date shows nothing, not an old number.
16. **Two containers.** The pages are compiled and served by the Python server. A second web server would add nothing.

## Known limits

- One data model for each server. The connection to the business database is set on the server, not in the app.
- Administrators share one draft of the model. Two people editing at once overwrite each other.
- Failed sign-ins are limited for each user name, so an attacker can delay that person.
- No single sign-on. Administrators create users and tell them their password.
- The text of a report is not checked against its figures. The AI is told to use calculated changes, and people should read what they pass on.
- A report is exported as PDF by the print function of the browser. The PowerPoint file is made in the browser too. It has its own simple layout, without a template of your company.
- A report keeps one earlier version.
- Attached tables: the first sheet, up to 2,000 rows and 30 columns. Old .xls files cannot be read. Visitors of a demo cannot attach files.
- Pictures need a model that reads them. Metriglot does not offer them with a key from DeepSeek itself, whose documentation does not mention pictures.
- Answers that are being written are lost when the server stops. Then the page offers to ask again.
- Dashboards compare cards with one group. Charts with two groups show only the current period.
- Charts choose their form from the shape of the result. Titles, colours and axes cannot be edited.
- A published version reaches only the server process that published it. Restart the others.
- For agents, the query log names the access key, not the person behind it.
- The query log keeps the latest 10,000 entries of each store.
- Questions need a DeepSeek, OpenCode or Claude key. Other services work only if they offer the Anthropic Messages API.
- Each query opens a new database connection.
- `min` and `max` work on numeric columns only.
- Filter values must match stored values. The agent looks them up first.
- A sum without rows counts as 0 in a formula. If no part of the formula has rows, it stays empty. So a login that may see only one part of a formula gets a wrong number, such as costs without income: give a login all tables of a formula or none.
- Results are JSON numbers, so amounts beyond about 15 significant digits lose precision.

## Roadmap

| Step | Content |
|---|---|
| 0.1 (now) | Core model, PostgreSQL, drafting, MCP over stdio and HTTP, English and Simplified Chinese |
| 0.2 (on `dev`) | Model builder in the browser. Chat with history, charts and feedback. Dashboards, reports with links and PowerPoint export, attachments, Excel download, users mapped to database logins, settings, overview, query log, access keys |
| 0.3 | Several data sources, connected in the app. Connection pool |
| 0.4 | MySQL and Apache Doris, Power BI as a source, CSV and Excel import |
| 0.5 | Sign-in with DingTalk and other services, verified answers, scheduled delivery |
| 0.6 | Year-to-date and moving totals, calculated columns |
| Later | SQL Server, ClickHouse, more interface languages |
