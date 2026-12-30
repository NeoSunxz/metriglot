# Metriglot

**一套指标，通用任何数据库、任何语言。**

Metriglot 是一个问数产品：用自己的话提问，得到带图表、表格和计算依据的回答。“营收”等指标由人统一定义一次：选表、连关系、写度量值，做法类似 Power BI 的模型视图。AI 只按名称选择指标和字段，SQL 由 Metriglot 生成。

[English](README.md)

> **状态：0.1，早期开发。** 目前只支持 PostgreSQL，每个服务对应一个数据模型，还不能用于生产。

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

第一次启动要加载示例数据，约一分钟；以后每次启动会补上新的日子。

发布的内容会一直保留，执行 `docker compose down -v` 才会删除。默认只有本机能打开；要开放给局域网，在 `.env` 里设置 `METRIGLOT_HOST`。

不用 Docker 时，需要 Python 3.11 或 3.12。演示会自带数据库，停止后自动删除：

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e '.[dev]'
python scripts/demo.py
```

编译网页需要 Node.js 20.19 以上：`cd frontend && npm ci && npm run build`。

打开网址，用户名填 `admin`，密码填上面设的管理员密码；也可以不登录，直接以访客身份试用。示例数据是一家虚构的户外用品零售商，在四个国家有 20 家门店和网店：从 2025 年 1 月到昨天的销售、退款、客流、目标、库存和广告，38 个指标，自带三个看板和一份写好的报告。数据里埋了几个经营问题，[示例说明](examples/retail/README.zh-CN.md)列出了可以用来检验 AI 的问题和答案。

另外还有三家公司，每家都把销售、财务、人力放在同一个模型里。在 `.env` 里设置 `METRIGLOT_EXAMPLE`，再执行一次 `docker compose up -d` 就能切换。不用 Docker 时：`python scripts/demo.py 8000 manufacturer`。

| `METRIGLOT_EXAMPLE` | 公司 | 行业特有的数据 |
|---|---|---|
| [`manufacturer`](examples/manufacturer/README.zh-CN.md) | 精密制造：连接器、线束、传感器，三个工厂 | 生产、采购、库存、应收 |
| [`software`](examples/software/README.zh-CN.md) | 云软件：四个区域、三种货币的订阅 | 经常性收入、客服、云成本 |
| [`clinics`](examples/clinics/README.zh-CN.md) | 连锁诊所：五个城市八家店 | 预约、保险理赔、医生 |

切换后，每家公司的对话、看板、报告各自保留；用户和设置是共用的。成员绑定的数据库账号要是这家公司有的，切换后请在“用户”里重新选一次。

**所有人可用**

- **对话**：提问、追问、修改问题、中途停止。历史对话会保留，可以搜索、置顶、重命名。回答里直接穿插图表和表格，AI 想了什么、查了什么都能展开看。结果可在图表、表格和透视表之间切换，也能查看 SQL，下载 Excel、CSV 和图片。可以直接粘贴截图或 Excel 里的表格，也可以上传文件，让 AI 和系统里的数据核对。常问的问题可以收藏。离开页面后回答会继续，完成时有通知。
- **看板**：数字、图表和表格，每次打开都是最新的。可以较上期或去年同期对比，按任意维度筛选，点一根柱子就能联动其他图表。可以直接在页面上搭，也可以从对话里加入；每个人只看到自己有权限的数据。
- **报告**：可以阅读和转发的文档，有摘要、发现、结论和建议。在对话里说“写一份上月经营分析”，或把已有对话整理成报告，报告在对话旁边打开，想改哪里直接说，也可以恢复上一版；还可以自己改文字、加图表，导出 PDF 或 PPT（PPT 里的图表仍可编辑）。文字由 AI 撰写，图表里的数字只能来自真实查询，写成后不再变化。报告默认只有自己能看；共享后，别人会看到里面的全部数字，不受各自权限限制。要发给没有账号的人，可以生成到期自动失效的链接。
- **指标说明**：每个指标的含义，以及可以按什么拆分。

**管理员可用**

- **概览**：提问次数、使用人数、Token 用量、失败率，以及没查到数据的问题。
- **数据模型**：选表、连关系、用一句话定义指标、和已知数字核对，然后发布，也可以退回旧版本。
- **用户**：每个人用自己的用户名登录，并绑定一个数据库账号，由它决定能看到哪些数据。
- **设置**：默认模型、每日提问次数和 token 上限、业务说明、首页示例问题，以及是否允许成员为报告生成免登录链接（管理员始终可以）。
- **反馈**和**查询记录**：大家对回答的评价，谁问了什么、实际执行的 SQL。
- **接入其他 AI**：给其他 AI 用的地址，以及决定对方能看到哪些数据的访问密钥。

提问需要在启动前设置 `DEEPSEEK_API_KEY`；用 [OpenCode](https://opencode.ai/docs/console/) 则设置 `OPENCODE_API_KEY`（按量付费；有 Go 订阅就再设 `OPENCODE_PLAN=go`。官方[说明](https://opencode.ai/docs/go/#where-can-i-use-it) Go 面向编程工具并监控滥用，只适合自己和团队用，不要用在公开演示上），用 Claude 则设置 `ANTHROPIC_API_KEY`；用 OpenCode 时，“设置”里会列出它目前的全部模型和价格；费用算在这个密钥上。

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
export METRIGLOT_STORE_DSN='postgresql://...'   # 能创建 metriglot schema，保存模型、用户、对话和记录
export METRIGLOT_ADMIN_PASSWORD='至少 12 个字符'
metriglot serve --schema public --http
```

如果你的表没有开启行级权限，查询会被拒绝。可以在**数据模型 → 选表 → 基本设置**里改成**所有人都能看到全部数据**。

也可以写成文件：

```bash
metriglot draft public > model.yaml   # 起草表、关系和基础指标
metriglot validate model.yaml         # 检查文件
metriglot check model.yaml            # 对照数据库检查
```

草稿必须人工确认，例如它不知道哪些订单才算营收。写法见[简单示例](examples/shop/model.yaml)和[完整示例](examples/retail/model.yaml)。

公式里没有数据的求和按 0 计算，所以没有退款的地方也能算出净营收。数据里的代码可以起名字，人和 AI 看到的是“德国”，查询时仍用 `DE`：

```yaml
- id: country
  column: country
  values: {DE: {en: Germany, zh-CN: 德国}, FR: {en: France, zh-CN: 法国}}
```

在职人数、库存、应收这类余额，通常每个月都记一次。指标加上 `balance: true` 后，一段时间只取最后一天的数，不会把各月加起来。所在表的时间字段必须是日期：

```yaml
- {id: headcount, table: staff_by_month, agg: count, balance: true}
```

指标可以用 `better: higher` 或 `better: lower` 说明越高越好还是越低越好，看板据此给涨跌上色。

`questions` 是首页的示例问题，每个可以写多种语言。管理员能在“设置”里换成自己的。

已有的文件用 `metriglot serve model.yaml --http` 在网页里打开。发布后 AI 立刻使用新版本，旧版本可以退回。设置管理员密码后，外部 AI 必须使用访问密钥。

其他设置：`METRIGLOT_COMPARE_DSNS`（更多数据库账号，用空格分隔，可分配给不同用户）、`DEEPSEEK_API_KEY`、`OPENCODE_API_KEY` 或 `ANTHROPIC_API_KEY`（提问必需，问题和查询结果会发给对应的 AI；两个都设时用 DeepSeek）、`METRIGLOT_AI_MODEL`（初始默认 `deepseek-flash`，管理员可在网页里改，复杂问题可换成 `deepseek-v4-pro`；用 Claude 时默认 `claude-opus-5-5`）、`METRIGLOT_AI_DAILY_LIMIT`（演示模式下所有访客每天共用的提问次数，默认 100）。

模型文件就是版本 1，每次启动都会重新读取。在网页里发布过新版本之后，以发布的版本为准，再改文件不会生效，启动时会有提示。

想放到网上给别人试用，见[免费部署演示服务器](docs/deploy-demo.zh-CN.md)。

参与开发前请看[贡献指南](CONTRIBUTING.md)（英文）：分支、提交规范和检查脚本 `scripts/check.sh`。改网页时先运行 `python scripts/demo.py`，再到 `frontend/` 里运行 `npm run dev`。

接入 AI 和权限设置见[英文说明](README.md#connect-an-ai-agent)，后续计划见[设计与路线图](docs/design.md)。

## 许可证

[Apache License 2.0](LICENSE)
