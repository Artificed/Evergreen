# 7. An event is stored first and then queued

Accepted on 22 December 2026.

## Problem

Stripe wants a quick answer, can send the same event more than once, and stops trying after a while. An event that got a 200 and was lost afterwards doesn't come back by itself.

## Options

- Do all the work before answering
- Only put the event in the queue
- Store the event, and let a DynamoDB stream put it in the queue
- Store the event, put it in the queue, and then answer

## Choice

The webhook function stores the raw event, puts its ID in the queue, and answers 200 after both have worked. If one of them fails it answers 500, and Stripe sends the event again.

Storing is one update that keeps the first version of the event and counts every delivery. A repeat always goes in the queue again, so an event that was stored right before a crash still gets there on Stripe's next try. The queue message only has the event's ID and type, and the event itself stays in the table for 30 days.

SQS only recognizes a repeat for 5 minutes. The processor checks the table as well, so it can skip events that it already handled.

## Downside

A repeat that comes after those 5 minutes goes through the queue for nothing. A DynamoDB row can hold 400 KB, so a bigger event would be refused until Stripe stops trying.
