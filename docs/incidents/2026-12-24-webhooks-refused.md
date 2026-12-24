# Webhooks were refused during a load test

24 December 2026, on a copy of staging that only existed for the test. No customer was affected.

## What happened

A load test sent 200 webhooks a second for 5 minutes. 2.6% of the answers were a 500 instead of a 200, and the events that were accepted waited longer and longer until they were applied. The copy had a stand-in for Stripe and 60 processors, while staging and production have 2.

| Promise | Goal | Measured |
| --- | --- | --- |
| Valid webhooks get a 200 | 99.9% | 97.4% |
| Events change the access of their customer within 60 seconds | 99.5% | 31% of the 35,279 events that were applied before the test was stopped |

The sender tried each refused webhook again, and all 60,000 were accepted in the end. When the test was stopped, about 30,000 events were still waiting in the queue, and 38 had used up their three tries and were in the dead-letter queue.

## Timeline

All times are UTC.

| Time | What happened |
| --- | --- |
| 11:06:48 | The load starts |
| 11:06:55 | The first webhook gets a 500 |
| 11:08 | Half of the events take about 50 seconds or longer |
| 11:09 | Nearly no event is applied within 60 seconds anymore |
| 11:11:51 | The last of 1,621 webhooks gets a 500, and the load ends |
| 11:12 | The test is stopped, and the search for the cause starts |
| 11:33 | The same load runs on the fixed version |
| 11:38 | It ends with an empty queue. 99.96% of the webhooks got a 200, and 99.98% of the events were applied within 60 seconds |

## Cause

The webhook's log only had one kind of error, `ThrottlingException`, so DynamoDB refused the writes. A new table takes 4,000 write units a second, and this one was at its limit the whole time.

Each event used 27 write units, and half of that was its own text. DynamoDB charges for the size of the whole row, also when a change is small. The row with the text was written once when the event arrived and twice more when it was marked as done. Refused writes use units too, so the queue couldn't catch up.

The first idea was wrong. All messages of a day shared one key, and a key takes about 1,000 write units a second. The metrics showed that this key only used about 370, so it wasn't the cause, but it would have been the next limit.

## What changed

- The text of an event and of an outgoing message is compressed, so an event uses 16 write units.
- The messages of a day are spread over ten keys.
- The webhook asks a busy table up to four times before it answers with a 500. Before, it asked twice.
- An error that passes by itself, like a busy table, doesn't use up the tries of an event anymore. The event is tried again for about 8 hours instead of three times.

[Pull request 38](https://github.com/Artificed/Evergreen/pull/38) has the first three changes, and [pull request 37](https://github.com/Artificed/Evergreen/pull/37) has the last one.
