# Example: an outdoor retailer

[简体中文](README.zh-CN.md)

A made-up retailer for outdoor gear with 20 stores and web shops in China, Germany, France and Japan. The data starts on January 1, 2025 and ends yesterday: every start of the demo adds the missing days. A day gets the same rows on every computer, so numbers can be compared.

| Data | Content |
|---|---|
| Sales | About 124,000 orders with 184,000 lines: discounts, costs, amounts in local currency and CNY |
| Refunds | About 10,000, with reasons |
| Visits | Visitors of each store and web shop, by day |
| Targets | Revenue target of each store, by day |
| Shelf checks | Every Monday, whether each store has each product |
| Advertising | Cost, impressions and clicks of the four web shops, by day |
| Members | About 14,000: level, age group, how they joined |
| Products | 32 in 6 categories |

The model has 38 measures for sales, discounts and profit, refunds, targets, visitors, stock, advertising, members and cancellations. Amounts are converted to CNY at fixed rates. "Revenue in local currency" keeps the original.

There are two database logins: `metriglot_all` sees everything, `metriglot_cn` only China.

## Questions to test an AI

Seven things are hidden in the data. The right column says what a good answer finds. Numbers use the data up to December 25, 2026.

| Question | What to find |
|---|---|
| Which stores missed their target in October and November? | 深圳南山店 (Shenzhen) and 北京朝阳店 (Beijing) are far behind, at 50% and 69% |
| Why did Shenzhen fall? | About 40% fewer visitors since mid-August, with the same conversion rate. The cause lies outside the store: building work in our story, but the data only shows the visitors |
| Why did Beijing fall? | Normal visitors, lower conversion. Shell, down and fleece jackets are sold out in about 80% of the checks since mid-September |
| What happened to hiking boots in Germany? | A refund rate of about 42% from October to mid-December, all because of quality |
| Douyin grows fast. Does it make money? | Revenue nearly doubles, but it has the lowest gross margin (about 53%) and the highest refund rate (about 15%), mostly because of the size |
| Does advertising for the German web shop pay off? | Its cost more than doubles from September and revenue does not follow. The return falls from about 9 to 5 |
| Why did the margin of jackets fall? | From about 62% to 51% since July. Discounts hardly changed, the cost grew |

More to try:

- Revenue and target for each month this year
- Which makes more profit, Double 11 or 618?
- How much does a platinum member spend, compared with a regular one?
- Which categories grew most from last November to this November?
- How many employees are there? (There is no such measure. The AI should say so instead of making one up.)

## Files

- `seed.sql`: tables, how the data is made, and who may see it
- `load.py`: the first load, and the missing days later
- `model.yaml`: the data model
- `checks.yaml`: known numbers for the Check page. Two are wrong on purpose
- `dashboards.yaml`: the shared dashboards to start with, three in each language
- `reports.yaml`: a finished review of November 2026, in both languages
