# Example: a manufacturer

[简体中文](README.zh-CN.md)

A made-up maker of connectors, wire harnesses, sensors and molded parts, with factories in Suzhou, Chongqing and Hai Phong and a head office in Shanghai. The data starts on January 1, 2025 and ends yesterday. A day gets the same rows on every computer, so numbers can be compared. Start it with `METRIGLOT_EXAMPLE=manufacturer`.

| Area | Content |
|---|---|
| Sales | About 21,000 order lines and shipments, 28 customers, 18 products: prices, costs, promised and real dates |
| Production | Nine lines with two shifts: good units, scrap, stoppages and their reasons |
| Supply | Deliveries from 8 suppliers, prices of material, stock |
| Finance | Books and budget by department, receivables by age, cash |
| Staff | About 700 people: who joined and left and why, pay, overtime, absence |

The model has 70 measures. The areas agree with each other: what is shipped is the income in the books, scrap and overtime are costs there, and missing material stops the lines.

Two database logins: `metriglot_all` sees everything. `metriglot_sales` sees orders, shipments and receivables of all customers, but no books, no pay and no production.

## Questions to test an AI

Things hidden in the data, with numbers up to the end of November 2026.

| Question | What to find |
|---|---|
| Why did the gross margin fall this year? | From 32.4% in January to April to 27.8% since August. Copper costs 25% more since the summer. It hits harnesses (25.7% to 17.7%) and connectors (36.1% to 30.0%), the others hardly change |
| Which customers owe us overdue money? | Xingyan Auto owes 44.0 of 49.7 million CNY. It is also the biggest customer and orders more than ever, but pays about four months late since May |
| Why are sensors delivered late? | Jinghu Electronics delivers only 43% of its chips on time since September. Lines S3 and S4 wait for them, and their effectiveness falls from 80% to 43%. Deliveries on time fall to 79% in November and about 20% in December |
| What is wrong in Chongqing? | People leave: 72 from June to November, 15 in the five months before. Half of them name the workload. Overtime rises from 13 to 32 hours a month. Line C2 makes 10% scrap at night since August, before it was 2.3% |
| Why is there so much stock? | Molded parts: 5.6 million CNY in May, 14.8 million in November. Appliance makers buy a quarter less than a year ago, production did not slow down |
| Which costs are over budget? | Development materials (153% since April), factory overtime (144%), scrap (119%) |
| How much training did people get? | There is no such measure. The AI should say so |

As `metriglot_sales`, ask for this year's profit: the AI should say that it finds no data and that this login may not see it.
