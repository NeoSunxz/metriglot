# 免费部署演示服务器

服务放在 Render，PostgreSQL 放在 Neon。免费额度核实于 2026-12-25：[Render](https://render.com/docs/free)、[Neon](https://neon.com/docs/introduction/plans)。

**只能放演示数据。** 知道地址的人都能查询数据、试用建模界面。只有管理员能保存、发布、创建密钥和查看查询记录。

## 1. 数据库（Neon）

1. 新建项目，地区选 **AWS Asia Pacific (Singapore)**，或离用户近的地区。选其他地区时，把 `render.yaml` 的 `region` 改成相近的。
2. 把 [`examples/retail/seed.sql`](../examples/retail/seed.sql) 粘贴到 SQL Editor，给**两行**账号都加上足够长的随机密码，再运行：

   ```sql
   CREATE ROLE metriglot_cn LOGIN PASSWORD '...';
   CREATE ROLE metriglot_all LOGIN PASSWORD '...';
   ```

3. 复制项目的连接串，把用户名和密码换成 `metriglot_all` 和刚设的密码。密码只用字母和数字，可以免去转义。

不要用默认的属主账号：它能绕过行级权限，Metriglot 会拒绝运行。

## 2. 服务（Render）

1. 把本仓库推送到 GitHub，私有仓库也可以。
2. 在 Render 选 **New → Blueprint**，选中仓库，把连接串填到 `METRIGLOT_DSN`。`METRIGLOT_COMPARE_DSNS` 填同样的连接串，但账号密码换成 `metriglot_cn` 的。
   其余设置可以留空：
   - `METRIGLOT_ADMIN_PASSWORD`（至少 12 个字符）和 `METRIGLOT_STORE_DSN`（Neon 原来的属主连接串）：开启保存、发布、访问密钥和查询记录。两个要么都填，要么都不填。
   - `DEEPSEEK_API_KEY`：开启“提问”页面。**访客提问的费用算在这个密钥上。** 所有访客每天共用 100 次，可用 `METRIGLOT_AI_DAILY_LIMIT` 修改，建议 DeepSeek 账户里只留少量余额。
3. 打开 `https://<你的服务名>.onrender.com`，会看到建模界面。MCP 地址是这个网址后面加 `/mcp`。

演示服务跟随 `main` 分支，把 `dev` 合并到 `main` 后会自动重新部署。

## 3. 接入 AI

把 `https://<你的服务名>.onrender.com/mcp` 添加为远程 MCP 服务。Claude Code 的命令：

```bash
claude mcp add --transport http metriglot https://<你的服务名>.onrender.com/mcp
```

可以试问：“2026 年 10、11 月哪个国家的退款率最高？是哪个商品造成的？”数据范围是 2026 年 1 月 1 日到 12 月 20 日。

## 限制

- 15 分钟没人访问，Render 会停止服务，下次打开约需 1 分钟。
- Render 每月含 750 小时运行时间；Neon 每个项目每月含 100 计算小时和 1 GB 存储，空闲 5 分钟休眠。
- 流量超出 Render 的额度时，绑定了付款方式才会扣费；没绑定则暂停服务。
