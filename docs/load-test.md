# Load tests

The workflow **Load test** makes a preview with a fake Stripe, sends it webhooks and deletes it again. A preview has the same functions, queues and tables as staging, but no firewall and no alarms. Stripe asks people not to load test their sandbox, so none of it reaches Stripe.

## Results

All of these ran on 24 December 2026, the last one on staging.

| Test | Processors | Result |
| --- | --- | --- |
| 200 webhooks a second for 5 minutes | 60 | All 60,000 events applied, 99.98% of them within 60 seconds. 22 of 60,622 requests got an error and worked when they were sent again |
| Stripe answers with a 503 for 3 minutes | 20 | All 3,600 events applied, the last one 2:40 after Stripe was back |
| Stripe takes 4 seconds longer for 3 minutes | 20 | All 3,600 events applied, 80% of them within 60 seconds and the slowest after 2:14 |
| A third of the webhook and processor runs crash for 2 minutes | 20 | All 3,600 events applied once, 94% of them within 60 seconds and the slowest after 3:02. 10% of the requests got an error and worked when they were sent again |
| The same webhook 100 times at once | 2 | All 100 got a 200 within half a second, and the event was applied once |

200 webhooks a second only work with the fake Stripe. Evergreen reads three lists from Stripe for every new event, which makes 600 requests a second, and the real one allows [100 in live mode, 25 in a sandbox, and 25 for each endpoint](https://docs.stripe.com/rate-limits). Staging and production take 50 webhooks a second, and their 2 processors stay near Stripe's limit while a burst waits in the queue. For more, Stripe would have to raise the limit, and the processor would have to read the lists once for all events of a customer in its batch.

## The first one failed

In the first test, 2.6% of the webhooks got a 500 instead of a 200. The events that were accepted waited longer and longer, and only 31% of the applied ones made it within 60 seconds. All webhooks were accepted when they were sent again, but about 30,000 events were still in the queue when the load ended.

The log of the webhook only had one kind of error, `ThrottlingException`, so DynamoDB refused the writes. A new table takes 4,000 write units a second, and this one was at its limit the whole time.

Each event used 27 write units, and half of that was its own text. DynamoDB charges for the size of the whole row, also when a change is small. The row with the text was written when the event arrived and again when it was marked as done, and the second write counted double because it was part of a transaction. Refused writes use units too, so the queue couldn't catch up.

The first idea was that one key got too many writes, because all messages of a day shared it and a key takes about 1,000 write units a second. The metrics showed that it only used about 370, so it wasn't the cause, but it would have been the next limit.

[Pull request 38](https://github.com/Artificed/Evergreen/pull/38) and [37](https://github.com/Artificed/Evergreen/pull/37) changed four things:

- The text of an event and of an outgoing message got compressed, so an event used 16 write units. Today the text of an event isn't saved at all.
- The messages of a day are spread over ten keys.
- The webhook asks a busy table up to four times before it answers with a 500. Before, it asked twice.
- An event gets up to 100 tries when the error passes by itself, like a busy table. Before, it got 3.
