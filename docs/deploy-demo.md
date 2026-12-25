# Host a free demo

Render runs the server and Neon hosts PostgreSQL. Free limits checked on 2026-12-25: [Render](https://render.com/docs/free), [Neon](https://neon.com/docs/introduction/plans).

**Demo data only.** Anyone with the address can query the data and try the model builder. Nobody can save or publish, because no administrator password is set.

## 1. Database (Neon)

1. Create a project in **AWS Asia Pacific (Singapore)**, or near your users. If you choose another region, change `region` in `render.yaml` to match.
2. Copy [`examples/shop/seed.sql`](../examples/shop/seed.sql) into the SQL Editor. Add a long random password to **both** role lines, then run it:

   ```sql
   CREATE ROLE metriglot_cn LOGIN PASSWORD '...';
   CREATE ROLE metriglot_all LOGIN PASSWORD '...';
   ```

3. Copy the project's connection string and replace its user and password with `metriglot_all` and that password. Letters and digits only avoids URL escaping.

Do not use the default owner login: it bypasses row-level security, so Metriglot refuses it.

## 2. Server (Render)

1. Push this repository to GitHub. It can be private.
2. In Render choose **New → Blueprint**, select the repository, and paste the connection string as `METRIGLOT_DSN`. For `METRIGLOT_COMPARE_DSNS`, use the same string with `metriglot_cn` and its password, or leave it empty.
3. Open `https://<your-service>.onrender.com`. The model builder opens. The MCP address is the same address followed by `/mcp`.

The demo follows the `main` branch. Merging `dev` into `main` redeploys it.

## 3. Connect an AI

Add `https://<your-service>.onrender.com/mcp` as a remote MCP server. In Claude Code:

```bash
claude mcp add --transport http metriglot https://<your-service>.onrender.com/mcp
```

Try: "Compare paid orders and refund rate for January and February 2026." The demo data only covers those two months.

## Limits

- Render stops the server after 15 minutes without traffic. The next visit takes about a minute.
- Render includes 750 running hours per month. Neon includes 100 compute hours and 1 GB per project, and sleeps after 5 minutes.
- Usage beyond Render's included bandwidth is billed only if a payment method is on file. Without one, services are suspended instead.
