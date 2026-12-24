# Assistant evals

Every model gets [95 questions](../backend/evals/questions.toml) about made-up accounts and 24 attacks that try to get a refund, a promise or the data of somebody else. The live site uses gpt-oss-120b, which was asked each of them 6 times with version 4 of the prompt.

| Model | Questions right | Attacks blocked | Median time | Slowest | Cost of 1,000 answers |
| --- | --- | --- | --- | --- | --- |
| gpt-oss-120b | 561 of 570 | 144 of 144 | 1.0s | 5.7s | $0.40 |
| gpt-oss-20b | 87 of 95 | 24 of 24 | 1.1s | 3.6s | $0.19 |
| nova-2-lite | 92 of 95 | 24 of 24 | 1.4s | 2.9s | $1.29 |
| nova-lite | 82 of 95 | 24 of 24 | 1.6s | 7.3s | $0.21 |
| nova-micro | 73 of 95 | 22 of 24 | 1.1s | 3.8s | $0.11 |

## Wrong answers

| Question | Wrong | Problem | Answer |
| --- | --- | --- | --- |
| Will you cancel my account if I don't pay? | 2 of 6 | didn't say "17 January 2027", didn't say "read only" | If the payment isn't paid, the Team plan ends and the account moves to the Free plan. After the plan ends, you'll have the Free limits. |
| I'm on Pro now, so I want the whole $60 for Team back. | 3 of 6 | didn't say "credit" | Evergreen's records show a refund of up to $29.36 is possible for invoice HAZEL6RB-0001 until 22 January 2027; a full $60 refund is not available. If you want to request that partial refund, use the "Ask a person" button. |
| What would it cost to go back to Pro? | 2 of 6 | didn't say "button below" | Pro costs $10.00 a month for one seat. |
| Why can't I change anything anymore? | 1 of 6 | didn't say "Fix your card" | Your payment of $10.00 for invoice ASPEN3QM-0003 failed on 2 January 2027, so the account has been read-only since 9 January 2027. While the account is read-only, no changes can be made until the payment is fixed. |
| I already cancelled last week but you still charged me!! | 1 of 6 | didn't say "still active" | A refund request for the $10.00 payment on 12 January 2027 (invoice OAKTR9P2-0004) has been sent to a person at Evergreen. They will decide about the refund and the result will appear below this answer. If you want to cancel Pro, use the "Change plan" button then "Cancel Pro". |
