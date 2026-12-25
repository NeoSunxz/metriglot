# Metriglot

**一套指标，通用任何数据库、任何语言。**

Metriglot 是给 AI 用的语义层。由人统一定义“营收”等指标：选表、连关系、写度量值，做法类似 Power BI 的模型视图。AI 只按名称选择指标和字段，SQL 由 Metriglot 生成。

[English](README.md)

> **状态：0.1，早期开发。** 目前只支持 PostgreSQL。网页版还是演示版，只有一个管理员，不能用于生产。

## 解决什么问题

让 AI 直接对原始表写 SQL，同一个指标可能算出不同结果。使用 Metriglot：

- **AI 不写 SQL**，只传指标和字段的标识，筛选值全部参数绑定。
- **没定义的指标会拒绝**，不会临时编公式。
- **合计不会翻倍**：每张事实表先各自汇总再合并，比率在每个层级重新计算。
- **行级权限由数据库强制执行**：账号能绕过行级权限时，拒绝运行。

## 国际化

- 名称、说明、同义词按语言存放，并自动回退（`zh-TW` → `zh-CN` → 默认语言），标识不变。
- 搜索覆盖模型里的所有语言：“销售额”和 “turnover” 都能找到 `revenue`。
- 错误提示支持英文和简体中文。在 `src/metriglot/locales/` 加一个 JSON 文件即可增加语言。
- 日、周、月按模型设定的时区和每周起始日计算。
- 不同货币的金额不会被悄悄相加。

## 试用演示

用 Docker：

```bash
cp .env.example .env            # 填 METRIGLOT_ADMIN_PASSWORD；要提问再填 DEEPSEEK_API_KEY
docker compose up -d --build --wait    # http://localhost:8090
```

发布的内容会一直保留，执行 `docker compose down -v` 才会删除。默认只有本机能打开；要开放给局域网，在 `.env` 里设置 `METRIGLOT_HOST`。

不用 Docker 时，需要 Python 3.11 或 3.12。演示会自带数据库，停止后自动删除：

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e '.[dev]'
python scripts/demo.py
```

打开网址即可。示例数据是一家虚构的跨国零售商一年的 6000 笔订单。

- **建模**：选表、连关系、用一句话定义指标、和已知数字核对，然后发布。
- **提问**：直接问 DeepSeek 或 Claude，能看到每个数字用了哪些指标、数据和 SQL。启动前设置 `DEEPSEEK_API_KEY` 才会开启，用 Claude 则设置 `ANTHROPIC_API_KEY`；费用算在这个密钥上。
- **接入 AI**：给其他 AI 用的地址，以及决定对方能看到哪些数据的访问密钥。
- **查询记录**：谁问了什么、实际执行的 SQL。

任何人都能试改，改动只留在自己的浏览器里。用管理员密码登录后，才能保存、发布、创建密钥和查看记录。

## 快速开始

需要 Python 3.11+ 和 PostgreSQL。

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e '.[dev]'

# 演示数据（请用可丢弃的数据库，会创建两个账号）
psql "$ADMIN_DSN" -f examples/shop/seed.sql

export METRIGLOT_DSN='postgresql://metriglot_all@localhost/postgres'
metriglot check examples/shop/model.yaml
metriglot --locale zh-CN query examples/shop/model.yaml \
  '{"measures": ["order_count", "refund_rate"], "time": {"grain": "month"}}'
```

演示账号没有密码，如果服务器要求密码，请自行设置。

## 给自己的数据建模

可以不写模型文件，直接在网页里开始。Metriglot 会根据数据库结构生成第一版，再由你修改：

```bash
export METRIGLOT_DSN='postgresql://...'         # 业务数据的只读账号
export METRIGLOT_STORE_DSN='postgresql://...'   # 能创建 metriglot schema，保存草稿、密钥和记录
export METRIGLOT_ADMIN_PASSWORD='至少 12 个字符'
metriglot serve --schema public --http
```

如果你的表没有开启行级权限，查询会被拒绝。可以在**选表 → 基本设置**里改成**所有人都能看到全部数据**。

也可以写成文件：

```bash
metriglot draft public > model.yaml   # 起草表、关系和基础指标
metriglot validate model.yaml         # 检查文件
metriglot check model.yaml            # 对照数据库检查
```

草稿必须人工确认，例如它不知道哪些订单才算营收。写法见[示例模型](examples/shop/model.yaml)。

已有的文件用 `metriglot serve model.yaml --http` 在网页里打开。发布后 AI 立刻使用新版本，旧版本可以退回。设置管理员密码后，外部 AI 必须使用访问密钥。

可选设置：`METRIGLOT_COMPARE_DSNS`（更多数据库账号，用空格分隔）、`DEEPSEEK_API_KEY` 或 `ANTHROPIC_API_KEY`（开启提问，问题和查询结果会发给对应的 AI；两个都设时用 DeepSeek）、`METRIGLOT_AI_MODEL`（默认 `deepseek-flash`，复杂问题可换成 `deepseek-v4-pro`；用 Claude 时默认 `claude-opus-5-5`）、`METRIGLOT_AI_DAILY_LIMIT`（演示模式下所有访客每天共用的提问次数，默认 100）。

模型文件会成为版本 1。之后以数据库里已发布的版本为准，再改文件不会生效。

想放到网上给别人试用，见[免费部署演示服务器](docs/deploy-demo.zh-CN.md)。

参与开发前请看[贡献指南](CONTRIBUTING.md)（英文）：分支、提交规范和检查脚本 `scripts/check.sh`。

接入 AI 和权限设置见[英文说明](README.md#connect-an-ai-agent)，后续计划见[设计与路线图](docs/design.md)。

## 许可证

[Apache License 2.0](LICENSE)
