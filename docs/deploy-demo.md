# Host a free demo

Render runs the server and Neon hosts PostgreSQL. Free limits checked on 2026-12-25: [Render](https://render.com/docs/free), [Neon](https://neon.com/docs/introduction/plans).

**Demo data only.** Anyone with the address can ask questions and try the model builder. Only administrators can publish a model, add users, create keys and read the query log.

## 1. Database (Neon)

1. Create a project in **AWS Asia Pacific (Singapore)**, or near your users. If you choose another region, change `region` in `render.yaml` to match.
2. Copy [`examples/retail/seed.sql`](../examples/retail/seed.sql) into the SQL Editor. Add a long random password to **both** role lines, then run it:

   ```sql
   CREATE ROLE metriglot_cn LOGIN PASSWORD '...';
   CREATE ROLE metriglot_all LOGIN PASSWORD '...';
   ```

3. Copy the project's connection string and replace its user and password with `metriglot_all` and that password. Letters and digits only avoids URL escaping.

Do not use the default owner login: it bypasses row-level security, so Metriglot refuses it.

## 2. Server (Render)

1. Push this repository to GitHub. It can be private.
2. In Render choose **New → Blueprint**, select the repository, and paste the connection string as `METRIGLOT_DSN`. For `METRIGLOT_COMPARE_DSNS`, use the same string with `metriglot_cn` and its password.
   - `METRIGLOT_STORE_DSN`: Neon's original owner connection string. Chats, reports and users are kept there.
   - `METRIGLOT_ADMIN_PASSWORD`, at least 12 characters: signs you in as `admin`. Leave it empty for a demo without administration.
   - `DEEPSEEK_API_KEY`: needed to ask questions. **Visitors' questions are billed to this key.** They share 100 questions a day; change that with `METRIGLOT_AI_DAILY_LIMIT`, and keep only a small balance on the DeepSeek account.
3. Open `https://<your-service>.onrender.com`. The start page opens. The MCP address is the same address followed by `/mcp`.

The demo follows the `main` branch. Merging `dev` into `main` redeploys it.

## 3. Connect an AI

Add `https://<your-service>.onrender.com/mcp` as a remote MCP server. In Claude Code:

```bash
claude mcp add --transport http metriglot https://<your-service>.onrender.com/mcp
```

Try: "Which country had the highest refund rate in October and November 2026, and which product caused it?" The data covers January 1 to December 20, 2026.

## Limits

- Render stops the server after 15 minutes without traffic. The next visit takes about a minute.
- Render includes 750 running hours per month. Neon includes 100 compute hours and 1 GB per project, and sleeps after 5 minutes.
- Usage beyond Render's included bandwidth is billed only if a payment method is on file. Without one, services are suspended instead.
