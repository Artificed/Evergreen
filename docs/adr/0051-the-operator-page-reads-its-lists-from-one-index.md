# 51. The operator page reads its lists from one index

Accepted on 23 December 2026.

## Problem

An operator has to see every customer, and which events failed and why. The table can't answer that, because its keys only lead to one customer or one event. The dead-letter queue knows which events failed, but not whose they are or what went wrong.

## Options

- Read the messages in the dead-letter queue
- Look through the whole table each time
- An index for each list
- One index that only holds the rows of a list

## Choice

One index with the name `lists`. A row is only in it as long as it has the fields `listed_in` and `listed_by`, which say what list it's on and where. Every customer is on one. An event gets on the other after its third failed try, when the processor saves the name of the error and the time on it, and the transaction that finishes the event takes it off again. The index copies the few values that the page shows, and never the body of an event.

Reading the queue instead would [hide its messages from everyone else for a while and only give a few at a time](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/APIReference/API_ReceiveMessage.html). It's still the queue that sends events back, because SQS moves all of them [in one task](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/sqs-configure-dead-letter-queue-redrive.html), and the page shows how many are in it.

Refund requests can use the same index later.

## Downside

The error is saved after the event has failed, so when the table is what doesn't work, an event can be in the queue and not on the list. The number from the queue shows that. All rows of a list also share one key, and DynamoDB takes [1,000 writes a second](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/bp-partition-key-design.html) for one key, so many more customers than here would have to be spread over several.
