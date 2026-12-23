# 61. The money for an answer is set aside first

Accepted on 24 December 2026.

## Problem

Anybody can ask the assistant on the live site, and every answer costs a little. The bill needs a limit that also holds when many people ask at the same moment.

## Options

- The budget in AWS, which sends an email some hours later
- Count what an answer has cost, and stop when the day's money is used up
- Set aside the most that an answer may cost before it's asked for

## Choice

One row in the table counts what was used today. Before a question goes into the queue, the API adds $0.007 to it, and DynamoDB refuses that when the sum would be more than $0.20. No answer in the test questions has cost more than a fifth of that amount. After the answer, the count gets what it really cost.

When nothing is left, the page says that the assistant is back tomorrow, and the question can still go to a person. $0.20 is enough for about 400 answers a day, and a whole month costs about $6 at most. One account can ask 20 questions, and only one at a time.

## Downside

When a function crashes or a question can't get into the queue, the money that was set aside stays counted until the next day. The day ends at midnight UTC for everybody.
