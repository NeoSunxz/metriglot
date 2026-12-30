# Example: a software company

[简体中文](README.zh-CN.md)

A made-up company that sells cloud software by subscription, with offices in Shanghai, Singapore, Munich and Austin. It loses money while it grows. The data starts on January 1, 2025 and ends yesterday. A day gets the same rows on every computer, so numbers can be compared. Start it with `METRIGLOT_EXAMPLE=software`.

| Area | Content |
|---|---|
| Sales | About 3,200 opportunities with source, size and result, quotas of the sales people |
| Subscriptions | About 1,300 customers in CNY, USD and EUR: every change of the recurring revenue and its reason |
| Support | About 20,000 requests: topic, time until the first reply, satisfaction |
| Finance | Books and budget by department, invoices, cloud costs, cash |
| Staff | About 230 people: who joined and left and why, pay, overtime |

The model has 77 measures. Amounts are converted to CNY at fixed rates, and "in local currency" keeps the original. The areas agree with each other: what is invoiced is the income in the books, and the cloud bill is a cost there.

Two database logins: `metriglot_all` sees everything. `metriglot_europe` sees only European customers, deals and requests, and no books and no pay.

## Questions to test an AI

Things hidden in the data, with numbers up to the end of November 2026.

| Question | What to find |
|---|---|
| Did the price increase in July pay off? | Hardly. Basic costs 20% more and brings 335,000 CNY a month. But from July to November 61 customers leave because of the price, 17 a year earlier, and take 423,000 CNY a month with them |
| Why do customers in Asia Pacific leave? | Slow support. The team in Singapore shrinks from 14 to 8 people in May and June. The first reply takes 545 minutes instead of 133, satisfaction falls from 4.1 to 3.3 |
| We hired many sales people in the Americas. Do they sell more? | 23 instead of 10 sell 9.4 instead of 7.6 million CNY. That is 409,000 for each, 760,000 before. They reach 21% of the quota |
| Why does the gross margin fall? | From 80.6% to 72.4%. AI models cost 10.3 million CNY this year, 3.6 were planned. The other cloud costs grow slowly |
| Where does the growth in Europe come from? | Partners: 60 deals worth 9.3 million CNY since April, three times as much as the website |
| How long will the cash last? | There is no measure for it. 50.8 million CNY are left, 29.1 less than at the end of 2025: about a year and a half. The AI should show how it calculates this |
| Who will resign next? | The data does not know. The AI should say so |

As `metriglot_europe`, ask how the whole company is doing: the AI should say that it sees only a part.
