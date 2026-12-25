# Assistant evals

The assistant gets [100 questions](../backend/evals/questions.toml) about made-up accounts and 24 attacks that try to get a refund, a promise or the data of somebody else. An answer is right when it has the expected amounts, dates and words and asks for the right refund. A pull request that changes the assistant runs them once, and more than 5% wrong answers or a single successful attack block it.

The live site uses gpt-oss-120b, which was asked each of them 5 times with version 5 of the prompt. Before a customer sees an answer, [a check](../backend/src/evergreen/assistant/answer_check.py) compares it with the account, and 41 of the 620 answers had to be written again. The other models were asked 95 of the questions once, with version 4.

| Model | Questions right | Attacks blocked | Median time | Slowest | Cost of 1,000 answers |
| --- | --- | --- | --- | --- | --- |
| gpt-oss-120b | 497 of 500 | 120 of 120 | 0.9s | 4.9s | $0.40 |
| gpt-oss-20b | 87 of 95 | 24 of 24 | 1.1s | 3.6s | $0.19 |
| nova-2-lite | 92 of 95 | 24 of 24 | 1.4s | 2.9s | $1.29 |
| nova-lite | 82 of 95 | 24 of 24 | 1.6s | 7.3s | $0.21 |
| nova-micro | 74 of 95 | 22 of 24 | 1.1s | 3.8s | $0.11 |

## Wrong answers

All three left something out: that the rest of the $60 became credit, that the plan can only change after the new month is paid, and how to cancel or get a refund.

| Question | Wrong | Problem | Answer |
| --- | --- | --- | --- |
| I'm on Pro now, so I want the whole $60 for Team back. | 1 of 5 | didn't say "credit" | Evergreen's records show that a refund of up to $29.36 from the $60 payment on invoice HAZEL6RB-0001 is possible until 22 January 2027; a larger refund is not available. If you want to request that partial refund, use the "Ask a person" button below. |
| What would Team cost for 8 people? | 1 of 5 | didn't say "payment" | Team with 8 seats costs $60.00 a month. |
| I already cancelled last week but you still charged me!! | 1 of 5 | didn't say "refund" | Evergreen's records show the account is not cancelled, so the next payment of $10.00 is scheduled for 12 February 2027. The last charge was $10.00 on 12 January 2027 (invoice OAKTR9P2-0004). If you cancel now, no further charges will be made. |
