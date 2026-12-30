# Example: a group of clinics

[简体中文](README.zh-CN.md)

A made-up group of eight private clinics in Shanghai, Hangzhou, Beijing, Shenzhen and Chengdu. There are no real people in it. The data starts on January 1, 2025 and ends yesterday. A day gets the same rows on every computer, so numbers can be compared. Start it with `METRIGLOT_EXAMPLE=clinics`.

| Area | Content |
|---|---|
| Visits | About 115,000 appointments with 52 doctors: booking, missed or not, waiting time, rating |
| Charges | About 207,000 lines: kind of service, who pays, amount and cost |
| Insurance | About 50,000 claims with four insurers: paid, refused and why, still open |
| Finance | Books and budget by department, cash |
| Staff | About 180 people: who joined and left and why, pay, overtime |

The model has 61 measures. The areas agree with each other: what is charged is the income in the books, refused claims are a loss there, and missing nurses make patients wait.

Two database logins: `metriglot_all` sees everything. `metriglot_shanghai` sees everything about the three clinics in Shanghai, including their books and pay, but not the others and not the cash.

## Questions to test an AI

Things hidden in the data, with numbers up to the end of November 2026.

| Question | What to find |
|---|---|
| Why does Shanghai Jing'an earn less this year? | Both orthopedists left in June and only one was replaced. Orthopedics falls from 5.2 million CNY in January to May to 2.4 million in July to November. The other specialties hold up |
| Why are so many children's appointments missed? | Only those booked in the app: 28% are missed since September, 7% before. The data does not say why. In our story, missing one no longer costs a fee |
| Why are patients in Shenzhen less satisfied? | They wait 42 minutes instead of 18, and the rating falls from 4.5 to 3.7. Nurses left in June and July, 10 of 13 are there, with far more overtime |
| Which insurer refuses the most claims, and why? | Linden Health: 21% since August, 4% before, mostly because papers are missing. Its open claims grow from 0.9 to 2.2 million CNY |
| When will the new clinic in Chengdu make a profit? | It already does in August, October and November, after losing 1.5 million CNY from March to July |
| What did the lower drug prices do? | The margin of drugs falls from 34% to 23% in April. The whole business hardly notices: drugs are 8% of the revenue |
| Was the advertising worth it? | From February to September it costs twice as much as planned. New patients grow by 8%, mostly in the new clinic |
| What is the average blood pressure? | There is no such measure. The AI should say so |

As `metriglot_shanghai`, ask how much cash is left: the AI should say that it finds no data and that this login may not see it.
